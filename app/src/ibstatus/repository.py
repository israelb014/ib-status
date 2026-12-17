"""All SQL used by the API and the worker."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from datetime import UTC, datetime, timedelta
from typing import Any

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.dialects.postgresql import insert as pg_insert

from ibstatus.checker import CheckResult, Target
from ibstatus.db import check_results, targets

# Histogram buckets in seconds for check latency.
LATENCY_BUCKETS: tuple[float, ...] = (0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0)


def sync_targets(conn: sa.Connection, items: Sequence[Target]) -> None:
    """Upsert configured targets and deactivate the ones removed from config."""
    for t in items:
        stmt = pg_insert(targets).values(id=t.id, name=t.name, url=t.url, active=True)
        stmt = stmt.on_conflict_do_update(
            index_elements=[targets.c.id],
            set_={"name": t.name, "url": t.url, "active": True},
        )
        conn.execute(stmt)
    ids = [t.id for t in items]
    conn.execute(sa.update(targets).where(targets.c.id.not_in(ids)).values(active=False))


def save_results(conn: sa.Connection, results: Iterable[CheckResult]) -> int:
    rows = [
        {
            "target_id": r.target_id,
            "checked_at": r.checked_at,
            "status_code": r.status_code,
            "latency_ms": r.latency_ms,
            "up": r.up,
            "cert_days_left": r.cert_days_left,
            "error": r.error,
        }
        for r in results
    ]
    if rows:
        conn.execute(sa.insert(check_results), rows)
    return len(rows)


def list_targets(conn: sa.Connection) -> list[dict[str, Any]]:
    q = (
        sa.select(targets.c.id, targets.c.name, targets.c.url)
        .where(targets.c.active.is_(True))
        .order_by(targets.c.id)
    )
    return [dict(r._mapping) for r in conn.execute(q)]


def target_exists(conn: sa.Connection, target_id: str) -> bool:
    q = sa.select(targets.c.id).where(targets.c.id == target_id)
    return conn.execute(q).first() is not None


def latest_status(conn: sa.Connection) -> list[dict[str, Any]]:
    """Latest check result per active target (targets without results included)."""
    latest = (
        sa.select(check_results)
        .ext(distinct_on(check_results.c.target_id))
        .order_by(check_results.c.target_id, check_results.c.checked_at.desc())
        .subquery()
    )
    q = (
        sa.select(
            targets.c.id,
            targets.c.name,
            targets.c.url,
            latest.c.checked_at,
            latest.c.status_code,
            latest.c.latency_ms,
            latest.c.up,
            latest.c.cert_days_left,
            latest.c.error,
        )
        .select_from(targets.outerjoin(latest, latest.c.target_id == targets.c.id))
        .where(targets.c.active.is_(True))
        .order_by(targets.c.id)
    )
    return [dict(r._mapping) for r in conn.execute(q)]


def history(
    conn: sa.Connection, target_id: str, hours: int, now: datetime | None = None
) -> list[dict[str, Any]]:
    since = (now or datetime.now(UTC)) - timedelta(hours=hours)
    q = (
        sa.select(
            check_results.c.checked_at,
            check_results.c.status_code,
            check_results.c.latency_ms,
            check_results.c.up,
            check_results.c.cert_days_left,
            check_results.c.error,
        )
        .where(check_results.c.target_id == target_id, check_results.c.checked_at >= since)
        .order_by(check_results.c.checked_at)
    )
    return [dict(r._mapping) for r in conn.execute(q)]


def metric_rows(conn: sa.Connection) -> list[dict[str, Any]]:
    """Aggregates per active target used to render Prometheus metrics."""
    bucket_cols = [
        sa.func.count().filter(check_results.c.latency_ms <= b * 1000).label(f"le_{i}")
        for i, b in enumerate(LATENCY_BUCKETS)
    ]
    agg = (
        sa.select(
            check_results.c.target_id,
            sa.func.count().label("total"),
            sa.func.count(check_results.c.latency_ms).label("latency_count"),
            sa.func.coalesce(sa.func.sum(check_results.c.latency_ms), 0).label("latency_sum_ms"),
            *bucket_cols,
        )
        .group_by(check_results.c.target_id)
        .subquery()
    )
    status = {r["id"]: r for r in latest_status(conn)}
    q = sa.select(agg).where(agg.c.target_id.in_(list(status)))
    out: list[dict[str, Any]] = []
    for row in conn.execute(q):
        m = dict(row._mapping)
        m["up"] = bool(status[m["target_id"]]["up"])
        m["buckets"] = [int(m.pop(f"le_{i}")) for i in range(len(LATENCY_BUCKETS))]
        out.append(m)
    return out
