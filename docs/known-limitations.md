# Known limitations

Things that work as designed for now, but a reader or user should know. To be summarised in the
README.

- **After an escalation, routine tasks are blocked.** Once a colleague is asked to call back
  (emergency, failed verification, "I want a person"), the agent only answers clinic questions and
  ends the call. A caller who then wants to book still has to wait for the callback.
- **No callback without a phone number.** A caller who is not identified and gives no valid
  Belgian or Dutch number cannot get a callback (text mode has no caller ID; Phase 3 adds it).
- **A model outage mid-turn.** If Gemini fails after a tool has already run (e.g. the caller was
  identified), the caller hears "technical problem" although the state moved on; the next turn
  continues from there.
- **Free-quota Gemini is rate limited** (HTTP 429). Fast scripted chats and the `-m llm` tests can
  hit it; production needs a paid quota and a fallback provider (ADR 6).
- **"06 1234567"** (a Dutch mobile number missing a digit) is a valid Belgian landline, so only the
  read-back catches it.
- **The number check misses number words** ("twenty euros") and invented facts without numbers.
