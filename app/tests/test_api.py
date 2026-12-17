from datetime import UTC, datetime, timedelta

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient

from ibstatus import repository
from ibstatus.api import create_app
from ibstatus.checker import CheckResult, Target


@pytest.fixture
def client(engine: sa.Engine) -> TestClient:
    return TestClient(create_app(engine))


def _seed(engine: sa.Engine) -> None:
    now = datetime.now(UTC)
    with engine.begin() as conn:
        repository.sync_targets(
            conn,
            [
                Target("site-a", "Site A", "https://a.test"),
                Target("site-b", "Site B", "https://b.test"),
                Target("site-c", "Site C", "https://c.test"),
            ],
        )
        repository.save_results(
            conn,
            [
                CheckResult("site-a", now - timedelta(hours=30), 200, 80.0, True, 50, None),
                CheckResult(
                    "site-a", now - timedelta(minutes=2), 500, 300.0, False, 50, "HTTP 500"
                ),
                CheckResult("site-a", now - timedelta(minutes=1), 200, 120.0, True, 49, None),
                CheckResult("site-b", now, None, None, False, None, "ConnectError"),
            ],
        )


def test_healthz(client: TestClient) -> None:
    assert client.get("/healthz").json() == {"status": "ok"}


def test_readyz_ok(client: TestClient) -> None:
    r = client.get("/readyz")
    assert r.status_code == 200
    assert r.json()["database"] == "up"


def test_readyz_db_down() -> None:
    bad = sa.create_engine("postgresql+psycopg://x:y@127.0.0.1:1/none")
    r = TestClient(create_app(bad)).get("/readyz")
    assert r.status_code == 503
    assert r.json()["database"] == "down"


def test_targets(client: TestClient, engine: sa.Engine) -> None:
    _seed(engine)
    ids = [t["id"] for t in client.get("/api/targets").json()]
    assert ids == ["site-a", "site-b", "site-c"]


def test_status_returns_latest_per_target(client: TestClient, engine: sa.Engine) -> None:
    _seed(engine)
    data = {s["id"]: s for s in client.get("/api/status").json()}
    assert data["site-a"]["up"] is True
    assert data["site-a"]["latency_ms"] == 120.0
    assert data["site-a"]["cert_days_left"] == 49
    assert data["site-b"]["up"] is False
    assert data["site-b"]["error"] == "ConnectError"
    assert data["site-c"]["checked_at"] is None


def test_history_window(client: TestClient, engine: sa.Engine) -> None:
    _seed(engine)
    r = client.get("/api/history/site-a", params={"hours": 24})
    assert r.status_code == 200
    body = r.json()
    assert body["hours"] == 24
    assert [x["status_code"] for x in body["results"]] == [500, 200]
    r48 = client.get("/api/history/site-a", params={"hours": 48}).json()
    assert len(r48["results"]) == 3


def test_history_unknown_target_404(client: TestClient, engine: sa.Engine) -> None:
    _seed(engine)
    assert client.get("/api/history/nope").status_code == 404


def test_history_validates_hours(client: TestClient, engine: sa.Engine) -> None:
    _seed(engine)
    assert client.get("/api/history/site-a", params={"hours": 0}).status_code == 422


def test_metrics(client: TestClient, engine: sa.Engine) -> None:
    _seed(engine)
    r = client.get("/metrics")
    assert r.status_code == 200
    text = r.text
    assert 'ibstatus_target_up{target="site-a"} 1.0' in text
    assert 'ibstatus_target_up{target="site-b"} 0.0' in text
    assert 'ibstatus_checks_total{target="site-a"} 3.0' in text
    assert 'ibstatus_check_latency_seconds_bucket{le="0.1",target="site-a"} 1.0' in text
    assert 'ibstatus_check_latency_seconds_bucket{le="+Inf",target="site-a"} 3.0' in text
    assert 'ibstatus_check_latency_seconds_count{target="site-b"} 0.0' in text
    assert 'ibstatus_check_latency_seconds_sum{target="site-a"} 0.5' in text
    assert "site-c" not in text


def test_metrics_empty_db(client: TestClient) -> None:
    r = client.get("/metrics")
    assert r.status_code == 200
    assert "# TYPE ibstatus_target_up gauge" in r.text
