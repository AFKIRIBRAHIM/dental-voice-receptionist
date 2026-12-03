"""Alembic environment. Uses DATABASE_URL from settings, or a URL passed in by the tests."""

from logging.config import fileConfig

from alembic import context
from sqlalchemy.engine import Connection

from receptionist.aio import run
from receptionist.config import Settings
from receptionist.db.models import Base
from receptionist.db.session import database_url, make_engine

config = context.config
if config.config_file_name is not None and config.attributes.get("configure_logger", True):
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def do_run_migrations(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=target_metadata)
    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    url = config.attributes.get("url") or database_url(Settings())
    engine = make_engine(url)
    async with engine.connect() as connection:
        await connection.run_sync(do_run_migrations)
    await engine.dispose()


if context.is_offline_mode():
    raise SystemExit("Offline (SQL script) migrations are not supported.")
run(run_async_migrations())
