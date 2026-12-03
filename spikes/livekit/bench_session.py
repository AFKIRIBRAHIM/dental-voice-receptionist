"""Drive the real AgentSession with synthetic callers, without a LiveKit room.

Run: uv run --project spikes/livekit python spikes/livekit/bench_session.py v1-mini flux
Not measured: network to the caller, echo, accents, noise. Synthetic speech is cleaner than people.
"""

import array
import asyncio
import logging
import os
import statistics
import sys
import time
import wave
from pathlib import Path
from typing import cast

import aiohttp
from dotenv import load_dotenv
from livekit import rtc
from livekit.agents.voice import io
from pipeline import RESULTS, Detector, LatencyLog, SttModel, build_session, make_agent

RATE = 16000
FRAME = RATE // 50  # 20 ms
CALLER_VOICE = "EXAVITQu4vr4xnSDxMaL"
log = logging.getLogger("spike")

# (id, language, spoken parts); parts are joined by a 1.2 s thinking pause. The *_break calls are
# one natural sentence with its own gap stretched: fairer to a detector that hears intonation.
CALLERS: list[tuple[str, str, list[str]]] = [
    ("en1", "en", ["Hi, I'd like to come in for a check-up next week."]),
    ("en2", "en", ["Can I move my appointment to Thursday afternoon?"]),
    ("en3", "en", ["I broke a tooth this morning and it really hurts."]),
    ("en_pause", "en", ["I'd like to book an appointment for", "next Tuesday at ten."]),
    ("en_break", "en", ["I'd like to book an appointment for... next Tuesday at ten."]),
    ("nl1", "nl", ["Goedemiddag, ik zou graag een afspraak maken voor een controle."]),
    ("nl2", "nl", ["Kan ik mijn afspraak verplaatsen naar donderdagmiddag?"]),
    ("nl3", "nl", ["Er is vanmorgen een vulling uitgevallen en het doet veel pijn."]),
    ("nl_pause", "nl", ["Ik wil graag een afspraak maken voor", "volgende dinsdag om tien uur."]),
    ("nl_break", "nl", ["Ik wil graag een afspraak maken voor... volgende dinsdag om tien uur."]),
]


class FakeMic(io.AudioInput):
    """Emits silence in real time, and queued speech when there is any."""

    def __init__(self) -> None:
        super().__init__(label="fake-mic")
        self._queue: list[bytes] = []
        self._next = time.perf_counter()
        self.idle = asyncio.Event()

    def say(self, pcm: bytes) -> None:
        size = FRAME * 2
        self._queue = [pcm[i : i + size].ljust(size, b"\0") for i in range(0, len(pcm), size)]
        self.idle.clear()

    async def __anext__(self) -> rtc.AudioFrame:
        self._next += FRAME / RATE
        await asyncio.sleep(max(0.0, self._next - time.perf_counter()))
        data = self._queue.pop(0) if self._queue else bytes(FRAME * 2)
        if not self._queue:
            self.idle.set()
        return rtc.AudioFrame(data, RATE, 1, FRAME)


class FakeSpeaker(io.AudioOutput):
    """Plays into the void in real time, and reports when playback started and ended."""

    def __init__(self) -> None:
        super().__init__(
            label="fake-speaker",
            capabilities=io.AudioOutputCapabilities(pause=False),
            sample_rate=24000,
        )
        self._started = 0.0
        self._pushed = 0.0
        self._timer: asyncio.TimerHandle | None = None
        self.cleared_at: float | None = None

    async def capture_frame(self, frame: rtc.AudioFrame) -> None:
        await super().capture_frame(frame)
        if not self._pushed:
            self._started = time.time()
            self.on_playback_started(created_at=self._started)
        self._pushed += frame.duration

    def flush(self) -> None:
        super().flush()
        if self._pushed and self._timer is None:
            left = max(0.0, self._started + self._pushed - time.time())
            self._timer = asyncio.get_running_loop().call_later(left, self._finish, False)

    def clear_buffer(self) -> None:
        if self._pushed:
            self.cleared_at = time.time()
            self._finish(True)

    def _finish(self, interrupted: bool) -> None:
        if self._timer:
            self._timer.cancel()
            self._timer = None
        played = min(self._pushed, time.time() - self._started)
        self._pushed = 0.0
        self.on_playback_finished(playback_position=played, interrupted=interrupted)


async def synth(http: aiohttp.ClientSession, text: str, lang: str, name: str) -> bytes:
    """Caller speech from ElevenLabs, cached so that reruns cost nothing."""
    path = RESULTS / "audio" / f"{name}.wav"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        async with http.post(
            f"https://api.elevenlabs.io/v1/text-to-speech/{CALLER_VOICE}?output_format=pcm_16000",
            headers={"xi-api-key": os.environ["ELEVEN_API_KEY"]},
            json={"text": text, "model_id": "eleven_flash_v2_5", "language_code": lang},
        ) as r:
            if r.status != 200:
                raise RuntimeError(f"ElevenLabs {r.status}: {(await r.text())[:200]}")
            pcm = await r.read()
        with wave.open(str(path), "wb") as w:
            w.setparams((1, 2, RATE, 0, "NONE", ""))
            w.writeframes(pcm)
    with wave.open(str(path), "rb") as w:
        return w.readframes(w.getnframes())


def stretch_gap(pcm: bytes) -> bytes:
    """Insert 1.2 s of silence at the longest quiet stretch inside the clip."""
    samples = array.array("h", pcm)
    step = RATE // 100
    margin = RATE // 2  # ignore silence at the very start and end
    best_len = best_end = run_len = 0
    for i in range(margin, len(samples) - margin, step):
        run_len = run_len + 1 if max(map(abs, samples[i : i + step])) < 300 else 0
        if run_len > best_len:
            best_len, best_end = run_len, i
    cut = (best_end - best_len * step // 2) * 2
    log.info("   pause inserted at %.2f s (natural gap %d ms)", cut / 2 / RATE, best_len * 10)
    return pcm[:cut] + bytes(int(RATE * 1.2) * 2) + pcm[cut:]


async def run(detector: Detector, stt: SttModel) -> None:
    async with aiohttp.ClientSession() as http:
        session = build_session(detector, stt, http)
        latency = LatencyLog(session, source="synthetic", detector=detector, stt=stt)
        mic, speaker = FakeMic(), FakeSpeaker()
        session.input.audio, session.output.audio = mic, speaker
        session.on("error", lambda ev: log.error("ERROR %s", str(ev.error)[:200]))
        await session.start(agent=make_agent(), record=False)
        await asyncio.sleep(2)

        only = os.environ.get("SPIKE_ONLY", "")  # e.g. "break" runs just those calls
        for name, lang, parts in (c for c in CALLERS if only in c[0]):
            clips = [await synth(http, p, lang, f"{name}-{i}") for i, p in enumerate(parts)]
            before, users = len(latency.turns), len(latency.user_turns)
            pcm = bytes(int(RATE * 1.2) * 2).join(clips)
            mic.say(stretch_gap(pcm) if name.endswith("_break") else pcm)
            await mic.idle.wait()
            # Wait until the agent has been quiet for 4 s, so that calls never overlap.
            quiet, deadline = 0, time.time() + 40
            while quiet < 40 and time.time() < deadline:
                await asyncio.sleep(0.1)
                answered = len(latency.turns) > before
                quiet = quiet + 1 if answered and session.agent_state == "listening" else 0
            heard = latency.user_turns[users:]
            flag = "  <-- turn cut short" if len(heard) > 1 else ""
            log.info("CALL %s expected=%r%s", name, " ".join(parts), flag)
            log.info("   heard=%r", heard)
            for t in latency.turns[before:]:
                log.info("   agent=%r", t["agent"])

        # Barge-in: talk over a long reply and time how fast the agent stops.
        clip = await synth(http, "Sorry, wacht even, ik heb nog een vraag.", "nl", "bargein")
        session.say("Dit is een lang antwoord dat onderbroken moet worden. " * 3)
        await asyncio.sleep(2)
        speaker.cleared_at, start = None, time.time()
        mic.say(clip)
        await mic.idle.wait()
        await asyncio.sleep(1)
        stopped = speaker.cleared_at
        log.info("BARGE-IN stop=%s", f"{(stopped - start) * 1000:.0f} ms" if stopped else "NO STOP")
        await session.aclose()

        for key in ("stt_final_ms", "end_of_turn_ms", "llm_first_token_ms", "tts_first_audio_ms"):
            vals = [t[key] for t in latency.turns if t[key] is not None]
            log.info("%-20s median=%s n=%d", key, statistics.median(vals or [0]), len(vals))
        totals = sorted(t["total_ms"] for t in latency.turns if not t["interrupted"])
        if totals:
            log.info("total_ms median=%s all=%s", statistics.median(totals), totals)


if __name__ == "__main__":
    load_dotenv(Path(__file__).parents[2] / ".env")
    logging.basicConfig(level=logging.WARNING, format="%(message)s")
    log.setLevel(logging.INFO)
    asyncio.run(run(cast(Detector, sys.argv[1]), cast(SttModel, sys.argv[2])))
