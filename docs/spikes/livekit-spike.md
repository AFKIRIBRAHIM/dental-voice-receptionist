# LiveKit spike: results

- Date: 2026-12-01
- Code: `spikes/livekit/` (throwaway; its own uv project, nothing imported into `src/`)
- Status: automated tests done, one human call in English in the browser, and the voice chosen. Dutch
  and Flemish human tests are still open.

## Conclusion

The LiveKit pipeline works end to end in English and Dutch, including in a real LiveKit room. It does
**not** meet the 800 ms target yet: the best setups have a median of about 880 to 1060 ms inside the
agent, and callers hear the reply about 350 to 400 ms later than that. A real English call had a median
of 1007 ms inside the agent. The caller called that "normal, not fast, not slow", so about 1 s is
accepted for now.

The gap does not come from LiveKit. The largest part is the time Gemini needs for its first token
(about 500 to 560 ms), then the speech-to-text final transcript. Both are replaceable parts, so
nothing here argues against ADR 1. The call also showed that conversation behaviour needs more work
than speed: names, phone numbers and closing the call (see "Problems found").

Suggested starting point for Phase 2: Deepgram Flux in eager mode on the EU endpoint, the local
`v1-mini` turn detector, and work on LLM latency first.

## What was tested

| Part | Choice |
|---|---|
| Framework | livekit-agents 1.9.0, Python 3.12, on a Windows PC |
| Speech to text | Deepgram Flux multilingual (default and eager) and Nova-3 (`multi`), model-improvement opt-out on |
| LLM | `gemini-3.5-flash-lite`, thinking `minimal` (its lowest level) |
| Text to speech | ElevenLabs `eleven_flash_v2_5`, one voice, language inferred from the text |
| Turn-taking | Silero VAD + LiveKit `TurnDetector` `v1` (hosted) and `v1-mini` (local), VAD barge-in |

Except for the human call, the callers are **synthetic**: ElevenLabs speech, invented sentences, no noise or accents, sample
sizes of about 10 turns per setup, one session. Treat differences below roughly 100 ms as noise.
Real callers will be harder, and Flemish was not tested at all.

## Latency

Medians in ms, from the end of the caller's speech to the agent's first audio frame. The stages
overlap (the LLM starts before the turn is confirmed), so they do not add up to the total.

| STT | Deepgram endpoint | Detector | STT final | End of turn | LLM first token | TTS first audio | **Total** | Total range |
|---|---|---|---|---|---|---|---|---|
| Flux default | global | v1-mini | 1015 | 1021 | 566 | 143 | **1796** | 1172–2617 |
| Flux eager | global | v1-mini | 761 | 762 | 647 | 140 | **1190** | 1028–1723 |
| Nova-3 | global | v1-mini | 299 | 577 | 551 | 135 | **980** | 904–1156 |
| Flux eager | EU | v1-mini | 542 | 578 | 510 | 133 | **1062** | 708–1776 |
| Nova-3 | EU | v1-mini | 190 | 576 | 560 | 135 | **882** | 765–1096 |
| Flux eager | EU | v1 | 369 | 577 | 561 | 139 | **1045** | 726–1419 |
| Nova-3 | EU | v1 | 229 | 576 | 518 | 136 | **886** | 785–1098 |

Totals cover 8 to 10 uninterrupted turns per row; stage medians include interrupted turns. In the four
EU rows, 6 of 40 turns were under 800 ms.

**Real LiveKit room**, with a synthetic caller measuring when it *hears* the reply (6 calls each,
v1-mini, EU endpoint): median 1269 ms with Flux eager and 1509 ms with Nova-3. The agent's own median
for those turns was 907 ms and 1134 ms. So the metric reported by the agent hides about 350 to 400 ms
of audio transport and buffering. The Nova-3 result is worse only because Gemini happened to be
slower during that run (first token 459 to 858 ms).

**Human call**: one English call by the developer from the browser (Agent Console), Flux eager, EU
endpoint, v1-mini, 12 turns, next to the closest synthetic results. All numbers are what the agent
reports, in ms (median).

| Caller | Turns | STT final | End of turn | LLM first token | TTS first audio | **Total** | Total range |
|---|---|---|---|---|---|---|---|
| **Human, browser** | 12 | 321 | 578 | 481 | 136 | **1007** | 702–3570 |
| Synthetic, real room | 6 | 215 | 578 | 481 | 135 | **907** | 761–1308 |
| Synthetic, no room (table above) | 8–10 | 542 | 578 | 510 | 133 | **1062** | 708–1776 |

- 3 of 12 turns were under 800 ms and 3 were over 2.5 s. Without those three the median is 865 ms.
- Two slow turns ("Um, so I want to remove my braces." and "Okay.") waited about 2.5 s for the end of
  the turn. That matches the 2.5 s maximum wait, so the detector probably judged them unfinished. It is
  the cost of not cutting people off.
- The slowest turn ("No. That's all.", 3570 ms) has normal stage times, so they do not explain it.
  The cause is unknown: an **open question for Phase 2**, when latency is logged on every turn.
- What the caller *heard* was not measured here. Adding the 350 to 400 ms seen with the synthetic
  caller gives a rough estimate of 1.4 s.
- The log labels both the human and the synthetic room calls `browser`; the human call is the last 12
  of 24 such rows.

What we learned:

- **Flux default waits about 1 s** before its final transcript. Eager mode cuts that, at the price of
  some wasted LLM calls.
- **The EU endpoint was faster** for us as well as better for privacy: 4 repeats of one clip took 318 to
  378 ms on the global endpoint and 171 to 209 ms on the EU one.
- **Silero's 550 ms silence wait overrides the turn detector's 300 ms minimum.** Lowering it to 250 ms
  cut the end-of-turn time by about 170 ms, but the total did not improve, because the LLM is the
  critical path.
- **TTS is not a problem**: 130 to 145 ms.

### LLM choice

First token, 6 runs each, free quota, `bench_components.py`:

| Model (lowest thinking level) | Result |
|---|---|
| `gemini-3.8-flash` (`low`) | 503 "high demand" on every attempt |
| `gemini-3.6-flash` (`minimal`) | 503 on every attempt |
| `gemini-4-hydrogen` (`low`) | 2 of 6 answered, 3.3 s and 27.5 s |
| `gemini-3.1-flash-lite` (`minimal`) | 497 ms at best, but up to 118 s |
| `gemini-3.5-flash-lite` (`minimal`) | median 527 ms, range 458 to 803 ms |

The very long values include silent SDK retries after 503s. Free quota has no availability guarantee, so
this says little about the paid service. `gemini-3.8-flash` should be retested with billing enabled.

## Turn detection: hosted versus local

Both work from this machine. Pause test: one natural sentence with 1.2 s of silence inserted at its
own gap ("Ik wil graag een afspraak maken voor … volgende dinsdag om tien uur"), one clip per
language.

| Setup | English pause | Dutch pause |
|---|---|---|
| Nova-3 + `v1-mini` | kept together, 7 of 7 | **cut in two, 7 of 7** |
| Nova-3 + `v1` | kept together, 4 of 4 | kept together, 4 of 4 |
| Flux default or eager + `v1-mini` | kept together, 9 of 9 | kept together, 9 of 9 |

- Hosted `v1` handled the Dutch pause better, with no measurable latency cost.
- With Flux, `v1-mini` is enough for this sentence, because Flux's own end-of-turn logic also waits.
- A harsher variant, with the two halves synthesised separately so that the first one sounds
  finished, was cut by most setups, including `v1` with Nova-3 in both languages. Flux never cut the
  English one. It is the less realistic test.
- In the human call, thinking pauses were not cut off, not even an "umm" between digits.
- One clip per language is far too few to generalise. This needs real Dutch and Flemish speakers.

### GDPR point from ADR 1

| | `v1` (hosted) | `v1-mini` (local) |
|---|---|---|
| Caller audio leaves our process | Yes, streamed to LiveKit Inference | No |
| Agent's last message sent | Yes, as context | No (not used) |
| EU-only guarantee | Only for agents deployed on LiveKit Cloud with region restriction | Not needed for this part |
| Cost | Included on LiveKit Cloud; metered when self-hosted | Free |

LiveKit's docs say [region restriction](https://docs.livekit.io/agents/models/inference.md#region-restriction)
does not apply to agents running elsewhere, such as a developer machine or our own server. So with a
Frankfurt project, `v1` is still not guaranteed to stay in the EU unless the agent itself is deployed in
`eu-central`. We default to `v1-mini`; the spike's `v1` runs used only synthetic audio.

Related privacy findings:

- **Recording is on for this LiveKit project** (`enable_recording` was true in the job). Unless told
  otherwise, `session.start()` follows that setting. The spike passes `record=False`; it should also be
  turned off in the project settings.
- **`dev` mode logs transcripts in plain text** (fields named `lk.pii.*`). Production logging must
  mask or drop them.
- Adaptive barge-in can use a LiveKit-hosted model, so the spike uses the local VAD mode.
- Gemini and ElevenLabs were called on their default endpoints, so the LLM and TTS are **not** EU-pinned.
  Vertex AI in an EU region and ElevenLabs' EU options need checking before real data is used.

## Dutch quality

- **Flux**: the three plain Dutch sentences were transcribed correctly in 21 of 21 cases (ignoring
  punctuation), without being told the language beforehand.
- **Nova-3 `multi`**: 5 of 12 contained an error, for example "ek sou graag een maken" (Afrikaans-like)
  for "ik zou graag een afspraak maken". It was fine in English. A fixed `nl` or `nl-BE` would
  probably do better, but the language must then be known in advance.
- **Replies**: every reply we inspected was in the caller's language, short, and used "u".
- **Voice**: the Dutch output has not been judged by a person yet. The English output scored 2.5 out of 5
  (see "Voice experiment").
- **Flemish**: not tested, neither recognition nor voice.

## What worked

- All six provider keys, all streaming, all variable names as the plugins expect them.
- Switching language between turns.
- Barge-in: the agent stopped 541 to 599 ms after the caller started talking. The default minimum speech
  length for an interruption is 500 ms, so most of that is configuration.
- Driving the real `AgentSession` without a room: useful for the Phase 4 audio evals.

## Problems found

1. The 800 ms target is missed (see above).
2. **The model invented an emergency line.** For a broken tooth it said "contact our emergency line", in
   both languages, although the prompt forbids inventing clinic facts. A prompt alone is not enough:
   this supports enforcing facts and triage in code.
3. It asked triage-style questions ("Is there any heavy bleeding?"). Triage needs a defined flow.
4. 503 errors from Gemini mean an LLM fallback is needed for production.
5. `livekit-plugins-google` 1.9.0 imports `httpx` but does not declare it (it declares `httpx2`), so
   the spike adds `httpx` itself.
6. When an agent process is killed, LiveKit hands its job to the next worker, even if the room is
   empty. Shut agents down cleanly.
7. `python agent.py dev` works but is deprecated in favour of the `lk` CLI.
8. The reply audio may be slightly different per language, because the TTS language is inferred from
   the text. Very short replies could be misread; not tested.
9. **Name misheard**: a surname was split into two words, the way "Jan Pieters" might become "Jan
   Peters" (invented example; the real name is left out). The agent never asked the caller to spell or
   confirm it.
10. **Phone number not validated**: the number noted was too short for a Belgian mobile number. The
    agent accepted it and did not read it back. The log does not show whether speech-to-text lost
    digits or the caller stopped early.
11. **No summary or confirmation** before closing the call.
12. **Scope is inconsistent**: it answered "What is the capital of Spain?" but refused a question about an
    election.
13. **Noise or "okay" became words** in the transcript ("Doug.", "class Sunday."), and the agent replied to
    "Doug." as if it were a real turn.

Problems 9 to 11 are the same lesson as problem 2: collecting and confirming details should be enforced in
code, not left to the prompt.

## Voice experiment

The spike never set a voice, so the human call used the plugin's default: "Bella", an American English
voice, sent as 22 kHz, 32 kbps MP3. That low bitrate may be part of the 2.5 score; it was not tested
separately. The pipeline now asks for uncompressed 24 kHz audio (`pcm_24000`) for the browser demo. A
phone line in Phase 3 will carry 8 kHz audio anyway, so this only helps the browser.

`voice_samples.py` saves one English and one Dutch sentence in 3 conversational library voices and 2
models (12 files), through the same plugin and settings as the agent.

| Voice | Native language |
|---|---|
| Hope (Natural, Clear and Calm) | American English |
| Lotte (Bright, Friendly & Warm) | Dutch (nl-NL) |
| Diederik (Authentic and Professional) | Flemish (nl-BE) |

Choice, by ear: **Diederik with `eleven_flash_v2_5`, one voice for both languages**, set in
`pipeline.py`.

- A native Flemish voice fits the clinic's main market, and Dutch callers from the Netherlands
  understand it. Whether they find it natural is not tested.
- Flash over Turbo: it was the developer's preference by ear, and it was also 20 to 40 ms faster to the
  first audio in almost every pair (single runs, so a weak signal).
- One voice keeps the code simple: no switching voices between languages.
- Diederik's MP3 samples reached full volume. Regenerated as 24 kHz PCM they stay below it, so this
  was probably an MP3 decoding artefact.
- To check in a real call: he speaks English with a Flemish accent.

## Next steps

1. Human test in Dutch and Flemish, and the open English cell in the table below.
2. Answer the open question about the 3570 ms turn.
3. Enable Gemini billing and retest `gemini-3.8-flash`; try one other LLM provider for latency.
4. About 1 s is accepted for now. Revisit it on a real phone line, which adds its own delay.

| Human test | English | Dutch (NL) | Flemish |
|---|---|---|---|
| Understood correctly? | Mostly; name misheard | | |
| Voice natural, 1–5 | 2.5 | | |
| Cut me off while I paused? | No, not even during "umm" between digits | | |
| Barge-in felt natural? | not reported | | |
| Felt fast enough? | Normal, not fast, not slow | | |

## How to run it

PowerShell, from the repo root. Keys come from `.env`.

```powershell
uv sync --project spikes/livekit

# Browser agent. Start it, then open https://cloud.livekit.io -> your project -> Agents ->
# Launch Console, choose "dental-spike", and allow the microphone. Use a headset.
uv run --project spikes/livekit python spikes/livekit/agent.py dev

# Hosted detector instead of local, or the other STT model
$env:SPIKE_DETECTOR = "v1"; $env:SPIKE_STT = "nova"
Remove-Item Env:SPIKE_DETECTOR, Env:SPIKE_STT   # back to the defaults

# Benchmarks (they use a little provider credit)
$env:PYTHONUTF8 = "1"
uv run --project spikes/livekit python spikes/livekit/bench_components.py
uv run --project spikes/livekit python spikes/livekit/bench_session.py v1-mini flux-eager

# Voice samples to compare by ear, saved in spikes/livekit/results/voices/
uv run --project spikes/livekit python spikes/livekit/voice_samples.py

# Synthetic caller in a real room: needs the agent running in another terminal, and
# bench_session.py to have been run once, because it creates the caller audio
uv run --project spikes/livekit python spikes/livekit/room_caller.py
```

Per-turn results go to `spikes/livekit/results/` (gitignored: it contains transcripts).
