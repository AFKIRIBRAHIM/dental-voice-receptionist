# 1. LiveKit for voice, a plain Python state machine for agent logic

- Status: accepted
- Date: 2026-12-01

## Context

The receptionist answers calls in English and Dutch, changes real appointments, and aims for
under about 800 ms between the caller finishing a turn and the agent's first audio.

These are two separate problems:

- **Voice:** audio transport, phone calls, turn-taking and barge-in, all in real time.
- **Agent logic:** what to ask next, which action is allowed, and when to escalate. Some rules must
  always hold, such as verifying a caller before changing a booking.

The logic must also run without audio, so that it can be tested quickly and cheaply in text and
later compared against a speech-to-speech model.

## Decision

1. **LiveKit Agents runs the voice layer.** LiveKit code stays in `receptionist.voice`.
2. **The agent logic is a plain Python state machine** in `receptionist.agent`, with no LiveKit
   imports. The states are greeting, identify, intent, task, confirm and close; every state can
   escalate. The LLM interprets the caller and writes replies. Code decides which transitions and
   actions are allowed.
3. **LangGraph is a possible later upgrade,** adopted only if a trigger below is met.

## Why

### LiveKit Agents

- It covers browser (WebRTC) and phone callers, so we can develop in the browser before paying for
  calls.
- It handles turn detection and interruptions, which are hard to build well. Its
  [turn detector](https://docs.livekit.io/agents/build/turns/turn-detector/) supports English
  and Dutch. Flemish is not listed separately, so we must test it.
- STT, LLM and TTS are replaceable, and realtime models are supported for the later benchmark.
- The framework is [open source (Apache 2.0)](https://docs.livekit.io/agents/) and can be
  self-hosted.

### Plain Python state machine

- Safety rules become code that can be unit tested, not instructions a model might ignore.
- Tests need no audio, network or API key.
- The flow is small and fixed, so a framework would add concepts without removing much code.
- It adds no framework overhead to the latency budget and is easy to step through.

## Alternatives considered

| Alternative | Why not now |
|---|---|
| Pipecat | Also a capable open-source voice framework. LiveKit was preferred because transport, SIP and agents come from one project. We have not benchmarked the two. |
| Hosted voice-agent platform | Fastest to demo, but hides the orchestration, latency and evaluation work this project is meant to show. |
| Twilio media streams, custom pipeline | Full control, but we would have to build turn-taking, interruptions and audio transport. |
| One LLM prompt with tools | Simplest, but the order of steps and the safety rules would depend on the model. |
| LangGraph from day one | Its main benefits ([persistence, human-in-the-loop](https://docs.langchain.com/oss/python/langgraph/overview)) matter most for long-running work. A call is one short session. |

## When to reconsider LangGraph

Any one of these is enough to open a new ADR:

- A conversation must pause and resume across calls or process restarts.
- A workflow must wait for staff approval.
- Independent branches or several agents make our transition code hard to follow or test.

LiveKit has a [LangGraph adapter](https://docs.livekit.io/agents/models/llm/langchain/) that wraps a
compiled graph as the session's LLM. The pages we read do not describe how interrupted turns or
checkpoints behave through it, so that needs its own spike.

## Consequences

- **Good:** the same logic serves text tests, browser, phone and the later benchmark.
- **Good:** replacing either half does not require rewriting the other.
- **Cost:** we write and maintain transitions, conversation state and the bridge to LiveKit.
- **Cost:** if a call drops, its in-memory state is lost. Bookings are safe in the database, but the
  caller starts the conversation again.
- **Risk:** the full turn detector model is served only through LiveKit's hosted inference. The
  smaller model can run locally, under LiveKit's own model licence. This limits self-hosting and
  needs a GDPR review.
- **Risk:** latency and Dutch/Flemish quality are unproven. The LiveKit spike at the end of Phase 0
  measures both. If it fails, this decision is revisited before Phase 1.
