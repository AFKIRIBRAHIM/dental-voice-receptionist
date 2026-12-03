"""Join a real LiveKit room as a synthetic caller and measure the reply as the caller hears it.

Start agent.py first, run bench_session.py once (it creates the audio), then:
uv run --project spikes/livekit python spikes/livekit/room_caller.py
"""

import array
import asyncio
import logging
import os
import statistics
import time
import uuid
import wave
from pathlib import Path

from dotenv import load_dotenv
from livekit import api, rtc

RATE = 16000
FRAME = RATE // 50
AUDIO = Path(__file__).parent / "results" / "audio"
CALLS = ["en1-0", "en2-0", "en3-0", "nl1-0", "nl2-0", "nl3-0"]
LOUD = 500  # sample level that counts as the agent speaking
log = logging.getLogger("spike")


class Caller:
    def __init__(self) -> None:
        self.source = rtc.AudioSource(RATE, 1)
        self.queue: list[bytes] = []
        self.speech_ended = 0.0
        self.agent_started = 0.0
        self.agent_last_loud = 0.0

    def say(self, name: str) -> None:
        with wave.open(str(AUDIO / f"{name}.wav")) as w:
            samples = array.array("h", w.readframes(w.getnframes()))
        # Drop trailing silence, so that "end of speech" is the real one.
        while samples and abs(samples[-1]) < 300:
            samples.pop()
        pcm, size = samples.tobytes(), FRAME * 2
        self.agent_started = self.speech_ended = 0.0
        self.queue = [pcm[i : i + size].ljust(size, b"\0") for i in range(0, len(pcm), size)]

    async def microphone(self) -> None:
        next_at = time.perf_counter()
        while True:
            speaking = bool(self.queue)
            data = self.queue.pop(0) if speaking else bytes(FRAME * 2)
            await self.source.capture_frame(rtc.AudioFrame(data, RATE, 1, FRAME))
            if speaking and not self.queue:
                self.speech_ended = time.perf_counter()
            next_at += FRAME / RATE
            await asyncio.sleep(max(0.0, next_at - time.perf_counter()))

    async def listen(self, track: rtc.Track) -> None:
        async for event in rtc.AudioStream(track, sample_rate=RATE, num_channels=1):
            if max(map(abs, event.frame.data)) > LOUD:
                self.agent_last_loud = time.perf_counter()
                if self.speech_ended and not self.agent_started:
                    self.agent_started = self.agent_last_loud

    async def wait_quiet(self, seconds: float, limit: float) -> None:
        deadline = time.perf_counter() + limit
        while time.perf_counter() < deadline:
            await asyncio.sleep(0.1)
            if self.agent_last_loud and time.perf_counter() - self.agent_last_loud > seconds:
                return


async def main() -> None:
    name = f"spike-{uuid.uuid4().hex[:8]}"
    token = (
        api.AccessToken()
        .with_identity("synthetic-caller")
        .with_grants(api.VideoGrants(room_join=True, room=name))
        .with_room_config(
            api.RoomConfiguration(agents=[api.RoomAgentDispatch(agent_name="dental-spike")])
        )
        .to_jwt()
    )
    caller, room = Caller(), rtc.Room()
    tasks: list[asyncio.Task[None]] = []

    @room.on("track_subscribed")
    def _on_track(track: rtc.Track, *_: object) -> None:
        if track.kind == rtc.TrackKind.KIND_AUDIO:
            tasks.append(asyncio.create_task(caller.listen(track)))

    await room.connect(os.environ["LIVEKIT_URL"], token)
    track = rtc.LocalAudioTrack.create_audio_track("mic", caller.source)
    options = rtc.TrackPublishOptions(source=rtc.TrackSource.SOURCE_MICROPHONE)
    await room.local_participant.publish_track(track, options)
    tasks.append(asyncio.create_task(caller.microphone()))

    await caller.wait_quiet(2, limit=40)
    log.info("greeting heard: %s", bool(caller.agent_last_loud))
    heard_ms: list[float] = []
    for call in CALLS:
        caller.say(call)
        for _ in range(200):
            await asyncio.sleep(0.1)
            if caller.agent_started:
                break
        if caller.agent_started:
            heard_ms.append((caller.agent_started - caller.speech_ended) * 1000)
            log.info("%s first agent audio heard after %.0f ms", call, heard_ms[-1])
        else:
            log.info("%s NO REPLY", call)
        await caller.wait_quiet(3, limit=25)
    if heard_ms:
        log.info("heard by caller: median=%.0f ms n=%d", statistics.median(heard_ms), len(heard_ms))
    for task in tasks:
        task.cancel()
    await room.disconnect()


if __name__ == "__main__":
    load_dotenv(Path(__file__).parents[2] / ".env")
    logging.basicConfig(level=logging.WARNING, format="%(message)s")
    log.setLevel(logging.INFO)
    asyncio.run(main())
