"""FastAPI application exposing status, history and Prometheus metrics."""

import logging
from collections.abc import Iterator
from typing import Annotated, Any

import sqlalchemy as sa
from fastapi import Depends, FastAPI, HTTPException, Query, Response
from prometheus_client import CONTENT_TYPE_LATEST, CollectorRegistry, generate_latest

from ibstatus import __version__, repository
from ibstatus.config import load_settings
from ibstatus.db import make_engine
from ibstatus.metrics import CheckMetricsCollector

log = logging.getLogger("ibstatus.api")


def create_app(engine: sa.Engine | None = None) -> FastAPI:
    eng = engine if engine is not None else make_engine(load_settings().database_url)
    app = FastAPI(title="IB Status API", version=__version__)

    def get_conn() -> Iterator[sa.Connection]:
        with eng.connect() as conn:
            yield conn

    Conn = Annotated[sa.Connection, Depends(get_conn)]  # noqa: N806

    def metric_rows() -> list[dict[str, Any]]:
        with eng.connect() as conn:
            return repository.metric_rows(conn)

    registry = CollectorRegistry()
    registry.register(CheckMetricsCollector(metric_rows))

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/readyz")
    def readyz(response: Response) -> dict[str, str]:
        try:
            with eng.connect() as conn:
                conn.execute(sa.text("SELECT 1"))
        except sa.exc.SQLAlchemyError as exc:
            log.warning("readiness check failed: %s", exc)
            response.status_code = 503
            return {"status": "unavailable", "database": "down"}
        return {"status": "ok", "database": "up"}

    @app.get("/api/targets")
    def get_targets(conn: Conn) -> list[dict[str, Any]]:
        return repository.list_targets(conn)

    @app.get("/api/status")
    def get_status(conn: Conn) -> list[dict[str, Any]]:
        return repository.latest_status(conn)

    @app.get("/api/history/{target_id}")
    def get_history(
        target_id: str,
        conn: Conn,
        hours: Annotated[int, Query(ge=1, le=24 * 30)] = 24,
    ) -> dict[str, Any]:
        if not repository.target_exists(conn, target_id):
            raise HTTPException(status_code=404, detail="target not found")
        return {
            "target_id": target_id,
            "hours": hours,
            "results": repository.history(conn, target_id, hours),
        }

    @app.get("/metrics")
    def metrics() -> Response:
        return Response(generate_latest(registry), media_type=CONTENT_TYPE_LATEST)

    return app


def app_factory() -> FastAPI:  # pragma: no cover - used by uvicorn --factory
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    return create_app()
