"""Alembic environment. The DB URL comes from the same env vars as the app."""

from alembic import context
from sqlalchemy import create_engine

from ibstatus.config import database_url_from_env
from ibstatus.db import metadata

config = context.config
url = config.attributes.get("database_url") or database_url_from_env()


def run_offline() -> None:
    context.configure(url=url, target_metadata=metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()


def run_online() -> None:
    engine = create_engine(url)
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=metadata)
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()


if context.is_offline_mode():
    run_offline()
else:
    run_online()
