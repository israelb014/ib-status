"""Database schema (SQLAlchemy Core) and engine helpers.

The schema itself is owned by Alembic migrations; these Table objects mirror it
for queries.
"""

from __future__ import annotations

import sqlalchemy as sa

metadata = sa.MetaData()

targets = sa.Table(
    "targets",
    metadata,
    sa.Column("id", sa.String(64), primary_key=True),
    sa.Column("name", sa.String(200), nullable=False),
    sa.Column("url", sa.String(2048), nullable=False),
    sa.Column("active", sa.Boolean, nullable=False, server_default=sa.true()),
    sa.Column(
        "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    ),
)

check_results = sa.Table(
    "check_results",
    metadata,
    sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
    sa.Column(
        "target_id",
        sa.String(64),
        sa.ForeignKey("targets.id", ondelete="CASCADE"),
        nullable=False,
    ),
    sa.Column("checked_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("status_code", sa.Integer, nullable=True),
    sa.Column("latency_ms", sa.Float, nullable=True),
    sa.Column("up", sa.Boolean, nullable=False),
    sa.Column("cert_days_left", sa.Integer, nullable=True),
    sa.Column("error", sa.Text, nullable=True),
)


def make_engine(url: str) -> sa.Engine:
    return sa.create_engine(url, pool_pre_ping=True, pool_size=5, max_overflow=5)
