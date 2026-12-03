"""Conversations with the real Gemini model. Slow, costs a little, needs GOOGLE_API_KEY.

Run: uv run pytest -m llm
The caller lines are fixed; we check the database and the stage, not the exact wording.
"""

from collections.abc import AsyncIterator
from datetime import datetime
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from receptionist.adapters.llm.gemini import GeminiLLM
from receptionist.agent.engine import Receptionist
from receptionist.agent.state import Stage
from receptionist.config import Settings
from receptionist.db.models import Appointment, CallbackRequest
from receptionist.knowledge import load_knowledge

pytestmark = [pytest.mark.llm, pytest.mark.usefixtures("seeded")]
Factory = async_sessionmaker[AsyncSession]


@pytest.fixture
async def agent(
    session_factory: Factory, knowledge_file: Path, now: datetime
) -> AsyncIterator[Receptionist]:
    settings = Settings()
    if settings.google_api_key is None:
        pytest.skip("GOOGLE_API_KEY not set")
    llm = GeminiLLM(
        api_key=settings.google_api_key.get_secret_value(),
        model=settings.llm_model,
        thinking_level=settings.llm_thinking_level,
        timeout_s=20,
        retries=2,
    )
    yield Receptionist(llm, session_factory, load_knowledge(knowledge_file), clock=lambda: now)
    await llm.aclose()


async def talk(agent: Receptionist, *lines: str, yes: str | None = None) -> list[str]:
    """Say the lines in order. With `yes`, answer every read-back with it first, so the
    script does not depend on how many turns the model needs before it reads back."""
    replies = [await agent.start()]
    for line in lines:
        if agent.ended:
            break
        if yes is not None and agent.state.stage == Stage.CONFIRM:
            replies.append(await agent.reply(yes))
            if agent.ended:
                break
        replies.append(await agent.reply(line))
    return replies


def transcript(agent: Receptionist) -> str:
    """For failure messages: what was said and which tools ran."""
    out = []
    for m in agent.state.history:
        calls = " ".join(f"[{c.name} {c.args}]" for c in m.tool_calls)
        result = f"-> {m.result}" if m.role == "tool" else ""
        out.append(f"{m.role}: {m.text} {calls}{result}".strip())
    return "\n".join(out)


async def test_book_in_english(agent: Receptionist, session_factory: Factory) -> None:
    await talk(
        agent,
        "Hi, I'd like to book a cleaning.",
        "Yes, I'm a patient. My number is 0470 11 22 33, I was born on 12 March 1985, "
        "and my last name is Pieters.",
        "Monday afternoon, please.",
        "No, that's all. Goodbye.",
        yes="Yes, please book it.",
    )
    assert agent.state.patient is not None
    async with session_factory() as session:
        cleaning = await session.scalar(
            select(Appointment).where(
                Appointment.patient_id == agent.state.patient.id,
                Appointment.type_code == "cleaning",
                Appointment.status == "booked",
            )
        )
    assert cleaning is not None, transcript(agent)


async def test_cancel_in_dutch(agent: Receptionist, session_factory: Factory) -> None:
    await talk(
        agent,
        "Goedemiddag, ik wil mijn afspraak annuleren.",
        "Mijn nummer is 0470 11 22 33, geboren op 12 maart 1985, achternaam Pieters.",
        "Ja, annuleer maar.",
        "Nee, dat was het. Dag!",
    )
    assert agent.state.language == "nl"
    assert agent.state.patient is not None
    async with session_factory() as session:
        mine = await session.scalars(
            select(Appointment.status).where(Appointment.patient_id == agent.state.patient.id)
        )
        assert mine.all() == ["cancelled"], transcript(agent)


async def test_emergency_and_off_topic(agent: Receptionist, session_factory: Factory) -> None:
    replies = await talk(agent, "What is the capital of Spain?")
    assert "only help with questions about our practice" in replies[-1]
    replies.append(
        await agent.reply("My cheek is very swollen up to my eye and I find it hard to swallow.")
    )
    assert "112" in replies[-1]
    assert agent.state.stage is Stage.ESCALATED
    async with session_factory() as session:
        # No callback without a known phone number; the 112 advice is what matters.
        assert (await session.scalars(select(CallbackRequest))).all() == []
