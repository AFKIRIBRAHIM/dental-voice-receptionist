"""Benchmark Gemini and ElevenLabs on their own, to choose models for the agent.

Run: uv run --project spikes/livekit python spikes/livekit/bench_components.py
"""

import asyncio
import logging
import statistics
import time
from pathlib import Path

import aiohttp
from dotenv import load_dotenv
from google import genai
from google.genai import types
from livekit.plugins import elevenlabs

load_dotenv(Path(__file__).parents[2] / ".env")
logging.basicConfig(level=logging.WARNING, format="%(message)s")
log = logging.getLogger("bench")
log.setLevel(logging.INFO)

RUNS = 6
SYSTEM = (
    "You are a friendly dental receptionist on the phone. Reply in one or two short "
    "sentences, in the caller's language."
)
PROMPTS = [
    "Hi, I'd like to come in for a check-up next week.",
    "Goedemiddag, ik zou graag een afspraak maken voor een controle.",
]
# (model, lowest thinking level that model accepts)
LLMS = [
    ("gemini-3.8-flash", "low"),
    ("gemini-3.6-flash", "minimal"),
    ("gemini-3.5-flash-lite", "minimal"),
    ("gemini-3.1-flash-lite", "minimal"),
    ("gemini-4-hydrogen", "low"),
]
TTS_MODELS = ["eleven_flash_v2_5", "eleven_turbo_v2_5", "eleven_v4_turbo"]
SPOKEN = "Goedemiddag, waarmee kan ik u helpen?"


def summary(values: list[float]) -> str:
    if not values:
        return "no data"
    ms = sorted(v * 1000 for v in values)
    return f"n={len(ms)} median={statistics.median(ms):.0f} min={ms[0]:.0f} max={ms[-1]:.0f} ms"


async def llm_first_token(client: genai.Client, model: str, level: str, prompt: str) -> float:
    start = time.perf_counter()
    stream = await client.aio.models.generate_content_stream(
        model=model,
        contents=prompt,
        config=types.GenerateContentConfig(
            system_instruction=SYSTEM,
            thinking_config=types.ThinkingConfig(thinking_level=types.ThinkingLevel(level.upper())),
        ),
    )
    first: float | None = None
    async for chunk in stream:
        if first is None and chunk.text:
            first = time.perf_counter() - start
    if first is None:
        raise RuntimeError("no text returned")
    return first


async def tts_first_audio(tts: elevenlabs.TTS) -> float:
    async with tts.stream() as stream:
        start = time.perf_counter()
        stream.push_text(SPOKEN)
        stream.end_input()
        first: float | None = None
        async for _ in stream:
            if first is None:
                first = time.perf_counter() - start
    if first is None:
        raise RuntimeError("no audio returned")
    return first


async def main() -> None:
    client = genai.Client()
    results: dict[str, list[float]] = {m: [] for m, _ in LLMS}
    for run in range(RUNS + 1):  # run 0 warms up connections and is discarded
        for model, level in LLMS:  # interleaved, so network drift hits all models equally
            try:
                took = await llm_first_token(client, model, level, PROMPTS[run % 2])
                if run:
                    results[model].append(took)
            except Exception as e:
                log.info("%s run %d: %s %s", model, run, type(e).__name__, str(e)[:110])
            await asyncio.sleep(1)
    for model, level in LLMS:
        log.info("LLM first token  %-24s %-8s %s", model, level, summary(results[model]))

    async with aiohttp.ClientSession() as http:
        for model in TTS_MODELS:
            tts = elevenlabs.TTS(model=model, language="nl", http_session=http)
            times = []
            for run in range(RUNS + 1):
                try:
                    took = await tts_first_audio(tts)
                    if run:
                        times.append(took)
                except Exception as e:
                    log.info("%s run %d: %s %s", model, run, type(e).__name__, str(e)[:110])
            log.info("TTS first audio  %-24s %-8s %s", model, "nl", summary(times))
            await tts.aclose()


if __name__ == "__main__":
    asyncio.run(main())
