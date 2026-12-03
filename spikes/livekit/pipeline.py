"""The pipeline shared by the browser agent and the benchmark."""

import json
import logging
import os
import time
from pathlib import Path
from typing import Any, Literal

import aiohttp
from livekit.agents import Agent, AgentSession, ConversationItemAddedEvent, inference
from livekit.agents.stt import STT
from livekit.plugins import deepgram, elevenlabs, google, silero
from livekit.plugins.elevenlabs.models import TTSEncoding

log = logging.getLogger("spike")

RESULTS = Path(__file__).parent / "results"  # gitignored: holds transcripts and audio

# EU endpoint: audio is processed in the EU, and it was faster in our tests.
DEEPGRAM_HOST = os.environ.get("SPIKE_DEEPGRAM_HOST", "api.eu.deepgram.com")

# Chosen by ear from voice_samples.py: Diederik, a native Flemish voice, for both languages.
TTS_VOICE = "9kBSa5emtWArU7U0792v"
TTS_MODEL = "eleven_flash_v2_5"
# Uncompressed 24 kHz instead of the plugin's default 22 kHz / 32 kbps MP3. Only for the browser:
# a phone line (Phase 3) carries 8 kHz anyway.
TTS_ENCODING: TTSEncoding = "pcm_24000"

Detector = Literal["v1", "v1-mini"]
SttModel = Literal["flux", "flux-eager", "nova"]

INSTRUCTIONS = """\
You are the friendly AI receptionist of a dental clinic, speaking on the phone.
- Answer in the language the caller last spoke: English or Dutch. In Dutch, use "u".
- Use one or two short sentences. No lists, no markdown, no emoji.
- Ask one question at a time.
- This is a test: you cannot book anything and you have no clinic information. Never invent
  opening hours, prices or available times; say a colleague will confirm them.
- Never give medical advice. For life-threatening signs, tell the caller to call 112.
"""
GREETING = (
    "Hello, you're speaking with the AI assistant of the dental clinic. How can I help you? "
    "U mag ook Nederlands spreken."
)


def build_session(
    detector: Detector, stt_model: SttModel, http: aiohttp.ClientSession | None = None
) -> AgentSession:
    """`http` is only needed outside a LiveKit job (the benchmark)."""
    extra: dict[str, Any] = {"http_session": http} if http else {}
    stt: STT
    if stt_model != "nova":
        if stt_model == "flux-eager":
            # Report a likely end of turn sooner, so the LLM can start early.
            extra_flux = extra | {"eager_eot_threshold": 0.3, "eot_threshold": 0.5}
        else:
            extra_flux = extra
        stt = deepgram.STTv2(
            model="flux-general-multi",
            language_hint=["en", "nl"],
            mip_opt_out=True,
            base_url=f"wss://{DEEPGRAM_HOST}/v2/listen",
            **extra_flux,
        )
    else:
        stt = deepgram.STT(
            model="nova-3",
            language="multi",
            mip_opt_out=True,
            base_url=f"https://{DEEPGRAM_HOST}/v1/listen",
            **extra,
        )
    return AgentSession(
        # Silero waits for this much silence first, so it sets a floor under the turn detector.
        vad=silero.VAD.load(
            min_silence_duration=float(os.environ.get("SPIKE_VAD_SILENCE", "0.55"))
        ),
        stt=stt,
        llm=google.LLM(
            model=os.environ.get("SPIKE_LLM", "gemini-3.5-flash-lite"),
            thinking_config={"thinking_level": os.environ.get("SPIKE_THINKING", "minimal")},
        ),
        # No fixed language: the model infers EN or NL from the text.
        tts=elevenlabs.TTS(voice_id=TTS_VOICE, model=TTS_MODEL, encoding=TTS_ENCODING, **extra),
        turn_handling={
            # No silent fallback, otherwise "v1" results could secretly be v1-mini.
            "turn_detection": inference.TurnDetector(
                version=detector, local_fallback=False, **extra
            ),
            # "adaptive" barge-in can use a LiveKit-hosted model; "vad" stays local.
            "interruption": {"mode": "vad"},
        },
    )


def make_agent() -> Agent:
    return Agent(instructions=INSTRUCTIONS)


class LatencyLog:
    """Writes one JSON line per completed turn.

    Stages overlap (the LLM may start before the turn is confirmed), so they do not add up
    to `total`, which is measured from end of speech to first agent audio.
    """

    def __init__(self, session: AgentSession, **labels: str) -> None:
        RESULTS.mkdir(exist_ok=True)
        self._path = RESULTS / f"turns-{time.strftime('%Y%m%d')}.jsonl"
        self._labels = labels
        self._user: dict[str, Any] = {}
        self._user_text = ""
        self.turns: list[dict[str, Any]] = []
        self.user_turns: list[str] = []
        session.on("conversation_item_added", self._on_item)

    def _on_item(self, ev: ConversationItemAddedEvent) -> None:
        item = ev.item
        if item.type != "message":
            return
        if item.role == "user":
            self._user, self._user_text = dict(item.metrics), item.text_content or ""
            self.user_turns.append(self._user_text)
            return
        metrics: dict[str, Any] = dict(item.metrics)
        if item.role != "assistant" or metrics.get("e2e_latency") is None:
            return  # e.g. the greeting, which answers no caller turn

        def ms(value: float | None) -> int | None:
            return None if value is None else round(value * 1000)

        turn = {
            **self._labels,
            "stt_final_ms": ms(self._user.get("transcription_delay")),
            "end_of_turn_ms": ms(self._user.get("end_of_turn_delay")),
            "llm_first_token_ms": ms(metrics.get("llm_node_ttft")),
            "tts_first_audio_ms": ms(metrics.get("tts_node_ttfb")),
            "total_ms": ms(metrics["e2e_latency"]),
            "interrupted": item.interrupted,
        }
        log.info("TURN %s", json.dumps(turn))
        turn |= {"user": self._user_text, "agent": item.text_content}
        self.turns.append(turn)
        with self._path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(turn, ensure_ascii=False) + "\n")
