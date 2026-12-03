# 2. Async SQLAlchemy with psycopg 3, and no repository layer

- Status: accepted
- Date: 2026-12-03

## Context

Services read and write appointments while a call is running. The voice layer (LiveKit Agents)
is async, so blocking database calls would stall audio for every caller on that worker.

## Decision

- **SQLAlchemy 2 in async mode, with psycopg 3** as the only driver. Alembic uses the same engine
  setup, so the app and the migrations cannot drift apart.
- **Services use the SQLAlchemy session directly.** There is no repository layer.
- **The caller of a service owns the transaction** (`async with factory.begin()`). Services only
  flush, so one tool call is one transaction.

## Why

- Async keeps database waits off the event loop that also moves audio.
- psycopg 3 supports sync and async, so we need one driver, not two (asyncpg + psycopg2).
- A repository layer would only forward calls to SQLAlchemy, which already abstracts SQL. The
  services are small enough to read without it. If a second storage backend appears, we add it then.

## Consequences

- On Windows, psycopg's async mode needs the selector event loop; `receptionist.aio.run` and the
  test setup choose it. LiveKit on Windows must be checked against this in Phase 2.
- `localhost` made async connections hang on Windows (IPv6 tried first, Postgres published on IPv4
  only), so the code connects to `127.0.0.1` and sets a 5 s connect timeout.
- Services depend on SQLAlchemy. That is accepted: it is not a provider we expect to swap.
