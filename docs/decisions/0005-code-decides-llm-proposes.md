# 5. The LLM proposes, the code decides

- Status: accepted
- Date: 2026-12-03

## Context

In the LiveKit spike, a prompt alone did not hold: the model invented an "emergency line", never
confirmed a misheard name, accepted a phone number that was too short, did not summarise before
closing, and answered some off-topic questions but not others.

## Decision

The state machine from ADR 1 (intent → identify → task → confirm, escalate from any stage) is
enforced with these mechanisms:

1. **Tools per stage.** The LLM only sees the tools of the current stage, and every call is
   checked again before it runs. A call in the wrong stage returns an error and changes nothing.
2. **Tokens instead of facts.** Slots and appointments reach the LLM as tokens (`S1`, `A1`). The
   patient comes from verification, never from LLM arguments. The model cannot book a time it
   invented or someone else's appointment.
3. **Read-back before every write.** Book, reschedule, cancel and register only create a pending
   change; the code reads back a summary and writes only after `confirm(yes)`.
4. **Fixed replies where it matters.** Read-backs, confirmations, the 112 advice, escalations,
   the off-topic refusal and the closing summary come from short templates in English and Dutch.
   A tool that returns a fixed reply ends the turn without a second LLM call (lower latency).
5. **Data checked in code.** Phone numbers (`phonenumbers`, Belgian or Dutch only), dates of birth
   and spelled names are parsed in code; errors get a specific question ("too short").
6. **Triage in code.** The LLM reports symptoms; `domain.triage` decides. Red-flag words force a
   `report_symptoms` call in the same turn.
7. **A number check on free text.** Numbers in an LLM reply must appear in a tool result, the
   prompt or the caller's words; otherwise the reply is replaced by "a colleague can tell you".

Identification comes after intent and only when the task needs it, so clinic questions need no
identity. Verification: phone number and date of birth must match exactly, the last name loosely
(speech errors). After two failures the caller gets a callback.

## Why

Each mechanism turns a spike failure into code that a unit test can check, instead of a prompt
line the model may ignore. The LLM still does what it is good at: understanding the caller and
wording replies.

## Consequences

- More code than "one prompt with tools", and templates make some replies less varied.
- A wrong tool choice costs a turn (the caller repeats), but cannot change data wrongly.
- The number check misses number words ("twenty") and invented facts without numbers. Phase 5
  adds stronger output checks.
- New patients confirm twice (registration, then booking). Acceptable for now; revisit with user
  tests.
