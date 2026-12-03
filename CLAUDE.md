# Dental Clinic AI Voice Receptionist

Portfolio project: a production-style AI voice receptionist for a dental clinic in Belgium / the Netherlands.
Goal: show solid engineering (clean architecture, evaluation, observability, latency, privacy), not just a demo.

## What the agent does
- Answers real phone calls in English and Dutch (incl. Flemish callers); discloses it is an AI assistant
- Books, reschedules, cancels and checks appointments
- Identifies callers (new vs existing patient; verify before changing a booking)
- Answers clinic questions (hours, address, prices, insurance, policies) from a knowledge file only, never invents facts
- Triage: urgent dental cases get an emergency slot or a human; life-threatening signs -> tell caller to call 112
- Escalates to a human / callback when asked, when confused twice, or when the caller is upset
- Never gives medical advice
- After each call: structured summary, SMS confirmation, staff notification, log

## Stack
- Telephony: Twilio (Belgian/Dutch number) -> LiveKit SIP
- Orchestration: LiveKit Agents (Python)
- VAD / turns: Silero VAD + LiveKit turn detector
- STT: Deepgram (compare Azure nl-BE later)
- LLM: fast model with strong tool calling (keep provider swappable)
- TTS: ElevenLabs (compare Cartesia / Azure nl-BE)
- Backend tools: FastAPI
- DB: PostgreSQL (Supabase); SQLite allowed for local tests
- Calendar: own DB is source of truth, synced to Google Calendar
- Knowledge: structured YAML file behind a `get_clinic_info(topic)` tool (RAG possible in v2)
- Notifications: Twilio SMS, Resend email
- Observability: Langfuse + OpenTelemetry
- Evals: own pytest harness with simulated patients (text mode + audio mode), LLM-as-judge + DB state assertions
- Dashboard: Streamlit (v1)
- Tooling: uv, ruff, mypy, pytest, Docker, docker-compose, GitHub Actions

## Architecture principles
- Agent logic (state machine, prompts, tools, guardrails) is independent of the voice layer, so it can run in text mode for tests and later in speech-to-speech mode for benchmarking
- Every external provider (STT, LLM, TTS, SMS, calendar) sits behind a small interface so it can be swapped
- Conversation state machine: greeting -> intent -> identify (only when the task needs it) -> task -> confirm -> close (+ escalate from any state); see ADR 5
- Identity: phone number + date of birth must match exactly, last name loosely; verify before changing or revealing a booking
- Latency budget: < ~800 ms from caller end-of-turn to agent audio; log latency per stage on every turn
- Use fillers ("Let me check the calendar...") during tool calls; support barge-in
- Normalise text before TTS (times, dates, prices spoken naturally per language)
- Privacy (GDPR): minimal data, masked phone numbers/names in logs, retention policy, secrets only in env vars

## Build phases
0. Setup: repo, tooling, CI, accounts, quick Dutch/Flemish STT+TTS quality check
   - Last step, LiveKit spike: minimal browser voice agent in `spikes/`, EN + NL, no tools, measure latency (throwaway code; never imported from `src/`)
1. Agent brain in text: DB schema + seed data, tools, state machine, prompts (EN + NL), text chat loop
2. Voice in browser: LiveKit agent pipeline, fillers, barge-in, text normalisation, latency logging
3. Real phone calls: Twilio -> LiveKit SIP, human transfer / callback, post-call summary, SMS, Calendar sync
4. Evaluation + observability: Langfuse traces, 30-50 scenarios in both languages, scores (task success, DB correctness, latency p50/p95), evals in CI
5. Hardening: guardrails, prompt-injection tests, GDPR handling, failure fallbacks
6. Showcase: Streamlit dashboard, README with architecture + decisions + metrics, demo video
Later: speech-to-speech vs pipeline benchmark, RAG for aftercare docs, waitlist, reminder calls

## Conventions
- Python 3.12, managed with uv; type hints everywhere; ruff + mypy clean
- Small, tested modules; tests next to features in `tests/`
- Config via pydantic-settings and `.env` (never commit `.env`)
- Work one phase at a time; finish with passing tests before moving on
- Explain trade-offs in `docs/decisions/` (short ADRs) -- they are part of the portfolio
