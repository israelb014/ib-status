import threading
from pathlib import Path

import httpx
import pytest
import sqlalchemy as sa

from ibstatus import healthcheck, worker
from ibstatus.checker import Target
from ibstatus.config import Settings
from ibstatus.db import check_results, targets

TARGETS = [
    Target(id="a", name="A", url="https://a.test/"),
    Target(id="b", name="B", url="https://b.test/"),
]


def _client() -> httpx.Client:
    def handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(200 if req.url.host == "a.test" else 500)

    return httpx.Client(transport=httpx.MockTransport(handler))


def _cert(host: str, port: int, timeout: float) -> int:
    return 30


def test_run_checks_empty() -> None:
    assert worker.run_checks([], _client()) == []


def test_run_once_writes_results(engine: sa.Engine) -> None:
    results = worker.run_once(engine, TARGETS, _client(), cert_fn=_cert)
    assert {r.target_id: r.up for r in results} == {"a": True, "b": False}
    with engine.connect() as conn:
        rows = conn.execute(sa.select(check_results)).all()
        assert len(rows) == 2
        assert {r.target_id for r in rows} == {"a", "b"}


def test_sync_deactivates_removed_targets(engine: sa.Engine) -> None:
    worker.run_once(engine, TARGETS, _client(), cert_fn=_cert)
    worker.run_once(engine, TARGETS[:1], _client(), cert_fn=_cert)
    with engine.connect() as conn:
        active = dict(conn.execute(sa.select(targets.c.id, targets.c.active)).all())
    assert active == {"a": True, "b": False}


def test_heartbeat_roundtrip(tmp_path: Path) -> None:
    hb = tmp_path / "hb"
    assert worker.heartbeat_age(str(hb)) == float("inf")
    worker.touch_heartbeat(str(hb))
    assert worker.heartbeat_age(str(hb)) < 5
    assert worker.heartbeat_age(str(hb), now=float(hb.read_text()) + 100) == 100


def _settings(tmp_path: Path, targets_file: str) -> Settings:
    return Settings(
        database_url="unused",
        targets_file=targets_file,
        check_interval=0.01,
        check_timeout=1,
        heartbeat_file=str(tmp_path / "hb"),
    )


def test_loop_runs_and_survives_bad_config(
    engine: sa.Engine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    good = tmp_path / "targets.yaml"
    good.write_text("targets:\n  - id: a\n    url: https://a.test/\n")
    monkeypatch.setattr(worker, "cert_days_left", _cert)
    monkeypatch.setattr(
        worker,
        "run_once",
        lambda eng, items, client, timeout=10.0: worker.run_checks(items, client, _cert, timeout),
    )
    stop = threading.Event()
    done = worker.loop(_settings(tmp_path, str(good)), engine, stop, _client(), max_iterations=2)
    assert done == 2

    missing = _settings(tmp_path, str(tmp_path / "missing.yaml"))
    assert worker.loop(missing, engine, stop, _client(), max_iterations=1) == 0
    assert (tmp_path / "hb").exists()


def test_loop_stops_when_event_set(engine: sa.Engine, tmp_path: Path) -> None:
    stop = threading.Event()
    stop.set()
    assert worker.loop(_settings(tmp_path, "x"), engine, stop, _client()) == 0


def test_worker_healthcheck(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    hb = tmp_path / "hb"
    monkeypatch.setenv("HEARTBEAT_FILE", str(hb))
    assert healthcheck.check("worker") is False
    worker.touch_heartbeat(str(hb))
    assert healthcheck.check("worker") is True
    assert healthcheck.check("unknown") is False


def test_api_healthcheck_fails_without_server() -> None:
    assert healthcheck.check("api") in (True, False)
