# 6. One small LLM interface; Gemini by default, a fake for tests

- Status: accepted
- Date: 2026-12-03

## Context

The LLM provider must be replaceable (cost, latency, quality, EU hosting), tests must not need a
network, and the spike showed Gemini returning 503 and 429 errors on the free quota.

## Decision

- The agent depends on one interface, `agent.llm.LLM`, with a single method:
  `complete(system, messages, tools, require_tool) -> text or tool calls`.
- `adapters.llm.gemini.GeminiLLM` implements it with `gemini-3.5-flash-lite`, thinking `minimal`
  (from settings). It retries 429/5xx once after 0.5 s (then 1 s if configured), and turns every
  failure into `LLMUnavailable`, which the agent answers with a fixed reply.
- Gemini's "thought signatures" are kept on tool calls and sent back, as Gemini 3 models require.
- `adapters.llm.fake.FakeLLM` returns scripted replies, for deterministic conversation tests.
- A `FallbackLLM(primary, backup)` wrapper is planned, not built: the interface already allows it.

## Why

A one-method interface is enough for our tool loop and easy to implement for another provider.
Turning every provider failure into one exception keeps the agent's error handling in one place.

## Consequences

- Real-model tests (`pytest -m llm`) are separate, not in CI, and flaky on the free quota: in one
  run two of three conversations failed with 503/429 before backoff was added.
- Retries add silence for a caller; production needs a second provider instead of longer waits.
- Provider features beyond tool calling (streaming, caching) are not used yet. Streaming is needed
  in Phase 2 for voice latency and will extend the interface.
