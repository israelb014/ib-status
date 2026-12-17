"""Background worker: checks every target on a fixed interval."""

from __future__ import annotations

import logging
import signal
import threading
import time
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx
import sqlalchemy as sa

from ibstatus import __version__, repository
from ibstatus.checker import CertFn, CheckResult, Target, cert_days_left, check_target
from ibstatus.config import Settings, load_settings
from ibstatus.db import make_engine
from ibstatus.targets import load_targets

log = logging.getLogger("ibstatus.worker")

USER_AGENT = f"IB-Status/{__version__} (+https://github.com/israelb014/ib-status)"


def run_checks(
    items: Sequence[Target],
    client: httpx.Client,
    cert_fn: CertFn = cert_days_left,
    timeout: float = 10.0,
) -> list[CheckResult]:
    if not items:
        return []
    with ThreadPoolExecutor(max_workers=min(16, len(items))) as pool:
        return list(pool.map(lambda t: check_target(t, client, cert_fn, timeout), items))


def run_once(
    engine: sa.Engine,
    items: Sequence[Target],
    client: httpx.Client,
    cert_fn: CertFn = cert_days_left,
    timeout: float = 10.0,
) -> list[CheckResult]:
    with engine.begin() as conn:
        repository.sync_targets(conn, items)
    results = run_checks(items, client, cert_fn, timeout)
    with engine.begin() as conn:
        repository.save_results(conn, results)
    for r in results:
        log.info(
            "checked target=%s up=%s status=%s latency_ms=%s cert_days=%s",
            r.target_id,
            r.up,
            r.status_code,
            r.latency_ms,
            r.cert_days_left,
        )
    return results


def touch_heartbeat(path: str) -> None:
    Path(path).write_text(str(int(time.time())), encoding="utf-8")


def heartbeat_age(path: str, now: float | None = None) -> float:
    """Seconds since the last heartbeat; infinity if missing."""
    try:
        ts = float(Path(path).read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return float("inf")
    return (now if now is not None else time.time()) - ts


def loop(
    settings: Settings,
    engine: sa.Engine,
    stop: threading.Event,
    client: httpx.Client,
    max_iterations: int | None = None,
) -> int:
    """Run checks until stop is set. Returns the number of successful iterations."""
    done = 0
    iterations = 0
    while not stop.is_set():
        started = time.monotonic()
        # Heartbeat proves the loop is alive (liveness), independent of DB health.
        touch_heartbeat(settings.heartbeat_file)
        try:
            items = load_targets(settings.targets_file)
            run_once(engine, items, client, timeout=settings.check_timeout)
            done += 1
        except (sa.exc.SQLAlchemyError, OSError, ValueError) as exc:
            log.error("check cycle failed: %s", exc)
        iterations += 1
        if max_iterations is not None and iterations >= max_iterations:
            break
        stop.wait(max(0.0, settings.check_interval - (time.monotonic() - started)))
    return done


def main() -> None:  # pragma: no cover - process entrypoint
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    settings = load_settings()
    engine = make_engine(settings.database_url)
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    log.info("worker starting, interval=%ss", settings.check_interval)
    with httpx.Client(headers={"User-Agent": USER_AGENT}) as client:
        loop(settings, engine, stop, client)
    log.info("worker stopped")


if __name__ == "__main__":
    main()
