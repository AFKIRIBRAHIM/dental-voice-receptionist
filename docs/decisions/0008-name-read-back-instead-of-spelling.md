# 8. Names: the agent spells them back; the caller spells only after a "no"

- Status: accepted
- Date: 2026-12-03

## Context

In the spike, a surname was misheard (split into two words) and never checked. Two ways to catch
that for new patients:

- **The caller spells** the last name letter by letter before registration.
- **The agent spells it back** ("Janssens: J, A, N, S, S, E, N, S. Is that correct?") and the
  caller corrects it if needed.

In the Phase 1 chat test, the model did not ask the caller to spell, although the prompt said so;
the code's read-back was what checked the name.

## Decision

The read-back is required and done by the code, for every registration. The caller is asked to
spell only when they say the read-back is wrong (`confirm(no)` on a registration).

## Trade-offs for voice

| | Caller spells first | Agent spells back (chosen) |
|---|---|---|
| Time per call | +10 to 20 s for every new patient | +5 s; spelling only when needed |
| Speech-to-text | letters are hard: "B"/"P"/"D"/"T" and "M"/"N" are often confused, more so on 8 kHz phone audio; Dutch callers may use a spelling alphabet ("A van Anton") | whole names use the recogniser's word model, which is usually right for common Belgian and Dutch names |
| Enforced by | the LLM asking for it (it did not, in our test) | code: no registration without the read-back |
| Weak spot | caller fatigue; spelled letters misheard too | a caller who says "yes" without listening to the letters |
| Rare names | best | needs the "no, it's..." correction step |

The read-back catches the same errors with less effort for most callers, and it does not depend on
the model following an instruction. The weak spot ("yes" without listening) is the reason the
letters are read out, not just the name.

## Consequences

- Phase 2 must check that spelled-back letters sound clear in both voices (Dutch letter names
  differ: "J" is "jee"), and may need text normalisation for this.
- If speech-to-text reports low confidence for a name (Phase 2/3), asking to spell first can be
  added for that case only.
- Existing patients are not affected: their last name is only compared loosely, with phone number
  and date of birth as the exact checks (ADR 5).
