"""Database engine and sessions (async SQLAlchemy with psycopg 3)."""

from sqlalchemy.engine import URL, make_url
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from receptionist.config import Settings

CONNECT_TIMEOUT_S = 5


def database_url(settings: Settings) -> URL:
    """`.env` may hold a plain postgresql:// URL; we always use the psycopg 3 driver."""
    url = make_url(settings.database_url.get_secret_value()).set(drivername="postgresql+psycopg")
    # docker-compose publishes Postgres on 127.0.0.1 only. "localhost" tries IPv6 (::1) first,
    # which on Windows made async connections hang.
    if url.host == "localhost":
        url = url.set(host="127.0.0.1")
    return url


def make_engine(url: URL) -> AsyncEngine:
    return create_async_engine(
        url, pool_pre_ping=True, connect_args={"connect_timeout": CONNECT_TIMEOUT_S}
    )


def make_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    # expire_on_commit=False: results stay readable after the transaction ends.
    return async_sessionmaker(engine, expire_on_commit=False)
