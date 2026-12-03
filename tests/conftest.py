"""Shared test setup.

Database tests use a separate database, `<name>_test`, on the Postgres from docker-compose. It is
migrated once per run, and every test runs in a transaction that is rolled back.
"""

import asyncio
from collections.abc import AsyncIterator, Callable, Iterator, Mapping
from datetime import datetime
from pathlib import Path

import psycopg
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy.engine import URL
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, AsyncSession, async_sessionmaker

from receptionist.config import CLINIC_TZ, REPO_ROOT, Settings
from receptionist.db.seed import seed
from receptionist.db.session import database_url, make_engine

# Fixed "now" for tests: Monday 7 December 2026, 09:00 in Brussels.
NOW = datetime(2026, 12, 7, 9, 0, tzinfo=CLINIC_TZ)


def pytest_asyncio_loop_factories(
    config: pytest.Config, item: pytest.Item
) -> Mapping[str, Callable[[], asyncio.AbstractEventLoop]]:
    # psycopg's async mode cannot use Windows' default (proactor) event loop. Elsewhere the
    # default loop is already a selector loop. The hook must always return a mapping.
    return {"selector": asyncio.SelectorEventLoop}


@pytest.fixture(scope="session")
def test_db_url() -> Iterator[URL]:
    url = database_url(Settings())
    test_url = url.set(database=f"{url.database}_test")
    admin = url.set(drivername="postgresql", database="postgres")
    try:
        conn = psycopg.connect(admin.render_as_string(hide_password=False), connect_timeout=5)
    except psycopg.OperationalError as e:
        pytest.exit(f"Postgres is not reachable. Start it with: docker compose up -d db\n{e}")
    with conn:
        conn.autocommit = True
        exists = conn.execute(
            "SELECT 1 FROM pg_database WHERE datname = %s", (test_url.database,)
        ).fetchone()
        if not exists:
            conn.execute(f'CREATE DATABASE "{test_url.database}"')

    config = Config(str(REPO_ROOT / "alembic.ini"))
    config.attributes["url"] = test_url
    config.attributes["configure_logger"] = False
    command.upgrade(config, "head")
    yield test_url


@pytest.fixture(scope="session")
async def engine(test_db_url: URL) -> AsyncIterator[AsyncEngine]:
    engine = make_engine(test_db_url)
    yield engine
    await engine.dispose()


@pytest.fixture
async def connection(engine: AsyncEngine) -> AsyncIterator[AsyncConnection]:
    async with engine.connect() as conn:
        transaction = await conn.begin()
        yield conn
        await transaction.rollback()


@pytest.fixture
def session_factory(connection: AsyncConnection) -> async_sessionmaker[AsyncSession]:
    """Sessions inside the test's transaction: their commits only release a savepoint."""
    return async_sessionmaker(
        bind=connection, expire_on_commit=False, join_transaction_mode="create_savepoint"
    )


@pytest.fixture
def now() -> datetime:
    return NOW


@pytest.fixture
async def seeded(session_factory: async_sessionmaker[AsyncSession]) -> None:
    async with session_factory.begin() as session:
        await seed(session, NOW.date())


@pytest.fixture
def knowledge_file() -> Path:
    return REPO_ROOT / "knowledge" / "clinic.yaml"
