"""Runtime configuration read from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote_plus


@dataclass(frozen=True)
class Settings:
    database_url: str
    targets_file: str
    check_interval: float
    check_timeout: float
    heartbeat_file: str


def database_url_from_env(env: dict[str, str] | None = None) -> str:
    """Build the SQLAlchemy URL.

    DATABASE_URL wins if set. Otherwise the URL is assembled from DB_HOST, DB_PORT,
    DB_NAME, DB_USER and DB_PASSWORD. DB_PASSWORD_FILE (a mounted Kubernetes Secret)
    takes precedence over DB_PASSWORD so the password never sits in the environment.
    """
    e = dict(os.environ) if env is None else env
    if e.get("DATABASE_URL"):
        return e["DATABASE_URL"]
    host = e.get("DB_HOST", "localhost")
    port = e.get("DB_PORT", "5432")
    name = e.get("DB_NAME", "ibstatus")
    user = e.get("DB_USER", "ibstatus")
    password_file = e.get("DB_PASSWORD_FILE")
    if password_file:
        raw = Path(password_file).read_text(encoding="utf-8").strip()
    else:
        raw = e.get("DB_PASSWORD", "")
    password = quote_plus(raw)
    return f"postgresql+psycopg://{user}:{password}@{host}:{port}/{name}"


def load_settings(env: dict[str, str] | None = None) -> Settings:
    e = dict(os.environ) if env is None else env
    return Settings(
        database_url=database_url_from_env(e),
        targets_file=e.get("TARGETS_FILE", "/config/targets.yaml"),
        check_interval=float(e.get("CHECK_INTERVAL_SECONDS", "60")),
        check_timeout=float(e.get("CHECK_TIMEOUT_SECONDS", "10")),
        heartbeat_file=e.get("HEARTBEAT_FILE", "/tmp/worker-heartbeat"),  # noqa: S108
    )
