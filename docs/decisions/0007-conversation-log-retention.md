# 7. Conversation logs: raw text in the database for 30 days, masked everywhere else

- Status: accepted (proposal; needs review before real patient data)
- Date: 2026-12-03

## Context

Transcripts are needed to debug and evaluate the agent, but they contain personal data (names,
phone numbers, dates of birth) and health data (symptoms, treatments), which GDPR treats as a
special category.

## Decision

- `conversations` and `conversation_turns` store the raw transcript, with `purge_after` set to
  30 days (`CONVERSATION_RETENTION_DAYS`). `services.conversations.purge_expired` deletes them; the
  turns go with them (cascade). Scheduling the purge is Phase 5.
- Tool arguments in the log are masked (phone `+32*******33`, names as initials, date of birth
  hidden, free text redacted). The terminal chat's debug output uses the same masking.
- Application logs never contain caller text or tool arguments.
- Patients store only what booking needs: name, phone, date of birth (for verification only) and
  language. No national register number, address or email.

## Consequences

- After 30 days a conversation cannot be replayed; evaluation datasets must be built from
  synthetic or consented calls.
- Appointments and callback requests are not purged by this; their retention is a separate
  decision before production.
