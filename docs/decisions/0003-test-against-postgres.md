# 3. Database tests run against Postgres, not SQLite

- Status: accepted
- Date: 2026-12-03

## Context

The rule "no double booking" must hold even when two calls take the same slot at the same moment.
The safest place to enforce it is the database itself.

## Decision

- Double booking is prevented by a Postgres **exclusion constraint**: booked appointments of one
  dentist may not overlap (`btree_gist`, `tstzrange`).
- Database tests run against **Postgres** in Docker: a separate `<name>_test` database, migrated once
  per run, with every test in a transaction that is rolled back. CI starts a Postgres service.
- Pure rules (slots, triage, phone numbers) are unit tests without a database.

## Why

SQLite has no exclusion constraints and handles time zones differently, so tests on SQLite would
pass while the real rule is untested. Rolled-back transactions keep the Postgres tests fast (well
under a second each) and independent.

## Consequences

- Running the tests needs `docker compose up -d db`. Without it the test run stops with that hint.
- The test that compares the migrations with the models catches a forgotten migration.
