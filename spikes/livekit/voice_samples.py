"""Save the same sentences in 3 voices x 2 models, to choose a voice by ear.

Uses the agent's own TTS plugin and settings (streaming, same output format, no fixed language),
so the files sound like the agent does in a browser call. The choice is in pipeline.py.
Run: uv run --project spikes/livekit python spikes/livekit/voice_samples.py
"""

import asyncio
import logging
import time
import wave
from pathlib import Path

import aiohttp
from dotenv import load_dotenv
from livekit.plugins import elevenlabs
from pipeline import TTS_ENCODING

log = logging.getLogger("spike")
OUT = Path(__file__).parent / "results" / "voices"  # gitignored

# Public ElevenLabs library voices, tagged "conversational".
VOICES = {
    "hope-en-us": "OYTbf65OHHFELVut7v2H",
    "lotte-nl-nl": "8B6lPskx1bcErhNkFdqo",
    "diederik-nl-be": "9kBSa5emtWArU7U0792v",
}
MODELS = ["eleven_flash_v2_5", "eleven_turbo_v2_5"]
SENTENCES = {
    "en": "Good afternoon, I can note your request for Tuesday at half past ten. "
    "Could you please spell your last name for me?",
    "nl": "Goedemiddag, ik kan uw aanvraag noteren voor dinsdag om half elf. "
    "Kunt u uw achternaam voor mij spellen, alstublieft?",
}


async def save(http: aiohttp.ClientSession, voice: str, model: str, lang: str) -> None:
    tts = elevenlabs.TTS(
        voice_id=VOICES[voice], model=model, encoding=TTS_ENCODING, http_session=http
    )
    pcm, rate, first = b"", 0, 0.0
    try:
        async with tts.stream() as stream:
            start = time.perf_counter()
            stream.push_text(SENTENCES[lang])
            stream.end_input()
            async for event in stream:
                first = first or (time.perf_counter() - start) * 1000
                rate = event.frame.sample_rate
                pcm += event.frame.data.tobytes()
    finally:
        await tts.aclose()
    if not pcm:
        raise RuntimeError(f"no audio for {voice} {model} {lang}")
    path = OUT / f"{lang}_{voice}_{model.split('_')[1]}.wav"
    with wave.open(str(path), "wb") as w:
        w.setparams((1, 2, rate, 0, "NONE", ""))
        w.writeframes(pcm)
    seconds = len(pcm) / 2 / rate
    log.info("%-36s %.1f s, first audio %.0f ms (single cold run)", path.name, seconds, first)


async def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    async with aiohttp.ClientSession() as http:
        for lang in SENTENCES:
            for voice in VOICES:
                for model in MODELS:
                    await save(http, voice, model, lang)


if __name__ == "__main__":
    load_dotenv(Path(__file__).parents[2] / ".env")
    logging.basicConfig(level=logging.WARNING, format="%(message)s")
    log.setLevel(logging.INFO)
    asyncio.run(main())
