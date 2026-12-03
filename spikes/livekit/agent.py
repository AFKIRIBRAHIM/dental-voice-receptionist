"""Browser voice agent. Run: uv run --project spikes/livekit python spikes/livekit/agent.py dev

Options (environment variables): SPIKE_DETECTOR=v1|v1-mini, SPIKE_STT=flux|flux-eager|nova

`dev` logs the LiveKit URL of the project at startup, so do not paste its output publicly.
"""

import os
from pathlib import Path
from typing import cast

from dotenv import load_dotenv
from livekit import agents
from pipeline import GREETING, Detector, LatencyLog, SttModel, build_session, make_agent

load_dotenv(Path(__file__).parents[2] / ".env")

server = agents.AgentServer()


@server.rtc_session(agent_name="dental-spike")
async def entrypoint(ctx: agents.JobContext) -> None:
    detector = cast(Detector, os.environ.get("SPIKE_DETECTOR", "v1-mini"))
    stt = cast(SttModel, os.environ.get("SPIKE_STT", "flux-eager"))
    session = build_session(detector, stt)
    LatencyLog(session, source="browser", detector=detector, stt=stt)
    # record=False: otherwise the cloud project setting decides whether audio and
    # transcripts are uploaded.
    await session.start(agent=make_agent(), room=ctx.room, record=False)
    await session.say(GREETING)


if __name__ == "__main__":
    agents.cli.run_app(server)
