"""Whole conversations through the engine, with a scripted LLM and a real database.

The fake LLM stands in for Gemini's decisions; everything else (stages, rules, templates,
database, log) is the real code.
"""

from collections.abc import Callable, Sequence
from datetime import datetime
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from receptionist.adapters.llm.fake import FakeLLM, calls, text
from receptionist.agent.engine import Receptionist
from receptionist.agent.llm import LLMReply, LLMUnavailable, Message, ToolSpec
from receptionist.agent.state import Stage
from receptionist.db.models import Appointment, Conversation, ConversationTurn
from receptionist.knowledge import load_knowledge

pytestmark = pytest.mark.usefixtures("seeded")
Factory = async_sessionmaker[AsyncSession]
Make = Callable[[Sequence[LLMReply]], tuple[Receptionist, FakeLLM]]


def patient_id(agent: Receptionist) -> int:
    assert agent.state.patient is not None
    return agent.state.patient.id


@pytest.fixture
def make(session_factory: Factory, knowledge_file: Path, now: datetime) -> Make:
    def build(script: Sequence[LLMReply]) -> tuple[Receptionist, FakeLLM]:
        llm = FakeLLM(script)
        agent = Receptionist(
            llm, session_factory, load_knowledge(knowledge_file), clock=lambda: now
        )
        return agent, llm

    return build


async def test_book_in_english_end_to_end(make: Make, session_factory: Factory) -> None:
    agent, llm = make(
        [
            calls("set_intent", intent="book"),
            calls(
                "lookup_patient",
                phone="0470112233",
                last_name="Pieters",
                date_of_birth="1985-03-12",
            ),
            calls("find_slots", appointment_type="cleaning", part_of_day="afternoon"),
            text("I have Monday 7 December at 13:30 with Dr. An Peeters. Does that suit you?"),
            calls("book", slot="S1"),
            calls("confirm", answer="yes"),
            calls("end_call"),
        ]
    )
    greeting = await agent.start()
    assert greeting.startswith("Goeiedag, u spreekt met de AI-assistent")

    reply = await agent.reply("Hi, I'd like to book a cleaning on Monday afternoon")
    assert reply == "Of course. Could I have your name, phone number and date of birth?"
    assert agent.state.language == "en"

    # What the caller said before identifying ("a cleaning on Monday afternoon") is reused:
    # after lookup_patient the LLM searches right away instead of asking again.
    reply = await agent.reply("Yes. 0470 11 22 33, born 12 March 1985, Pieters")
    assert reply == "I have Monday 7 December at 13:30 with Dr. An Peeters. Does that suit you?"
    # Identification offered only the identification tools (and the always-available ones).
    assert "lookup_patient" in llm.requests[1].tools
    assert "find_slots" not in llm.requests[1].tools
    next_step = llm.requests[2].messages[-1].result
    assert next_step is not None and "call find_slots now" in next_step["next"]

    reply = await agent.reply("Yes, that one")
    assert reply.endswith("Shall I book it?")
    async with session_factory() as session:
        assert (
            await session.scalar(
                select(Appointment).where(
                    Appointment.type_code == "cleaning",
                    Appointment.patient_id == patient_id(agent),
                )
            )
            is None
        )

    reply = await agent.reply("Yes please")
    assert (
        reply
        == "Done, you're booked for Monday 7 December at 13:30. Anything else I can help with?"
    )

    reply = await agent.reply("No, that's all. Bye!")
    assert reply == (
        "To sum up: your cleaning is booked for Monday 7 December at 13:30. "
        "Thanks for calling, goodbye!"
    )
    assert agent.ended

    async with session_factory() as session:
        booked = await session.scalar(
            select(Appointment).where(
                Appointment.type_code == "cleaning",
                Appointment.patient_id == patient_id(agent),
            )
        )
        conversation = (await session.scalars(select(Conversation))).one()
        turns = (await session.scalars(select(ConversationTurn))).all()
    assert booked is not None and booked.status == "booked"
    assert conversation.outcome == "book"
    assert conversation.ended_at is not None
    lookup = next(t for t in turns if t.tool_name == "lookup_patient")
    assert lookup.tool_args == {
        "phone": "047*****33",
        "last_name": "P.",
        "date_of_birth": "****-**-**",
    }


async def test_reschedule_in_dutch(make: Make, session_factory: Factory) -> None:
    agent, _ = make(
        [
            calls("set_intent", intent="reschedule"),
            calls(
                "lookup_patient",
                phone="0470112233",
                last_name="Pieters",
                date_of_birth="1985-03-12",
            ),
            calls("find_slots", appointment_type="checkup", date_from="2026-12-14"),
            text("Ik heb maandag 14 december om 8.30 uur. Past dat?"),
            calls("reschedule", appointment="A1", slot="S1"),
            calls("confirm", answer="yes"),
        ]
    )
    await agent.start()
    reply = await agent.reply("Goedemiddag, ik wil mijn afspraak verplaatsen naar volgende maandag")
    assert reply == "Natuurlijk. Mag ik uw telefoonnummer, geboortedatum en achternaam?"
    reply = await agent.reply("0470 11 22 33, 12 maart 1985, Pieters")
    assert reply == "Ik heb maandag 14 december om 8.30 uur. Past dat?"  # no second "when?"
    reply = await agent.reply("Ja, dat is goed")
    assert reply == (
        "Ik verplaats uw controle van vrijdag 11 december om 10.00 uur naar maandag 14 december "
        "om 8.30 uur, bij Dr. An Peeters. Is dat goed?"
    )
    reply = await agent.reply("Ja")
    assert reply.startswith("Gelukt, uw afspraak staat nu op maandag 14 december om 8.30 uur.")
    async with session_factory() as session:
        statuses = (
            await session.scalars(
                select(Appointment.status).where(Appointment.patient_id == patient_id(agent))
            )
        ).all()
    assert sorted(statuses) == ["booked", "rescheduled"]


async def test_invented_numbers_are_replaced(make: Make) -> None:
    agent, _ = make([text("Bel gerust onze spoedlijn op 0800 12 345.")])
    await agent.start()
    reply = await agent.reply("Hebben jullie een spoednummer?")
    assert reply == "Dat weet ik niet zeker, maar een collega kan het u zeggen."


async def test_numbers_from_tool_results_are_fine(make: Make) -> None:
    agent, _ = make(
        [
            calls("get_clinic_info", topic="prices"),
            text("Een controle kost 30 euro, en een tandreiniging 75 euro."),
        ]
    )
    await agent.start()
    reply = await agent.reply("Wat kost een controle?")
    assert reply == "Een controle kost 30 euro, en een tandreiniging 75 euro."


async def test_red_flags_force_triage(make: Make) -> None:
    agent, llm = make([calls("report_symptoms", symptoms=["breathing_difficulty", "swelling"])])
    await agent.start()
    reply = await agent.reply("Mijn wang is heel dik en ik kan moeilijk ademen")
    assert llm.requests[0].require_tool == "report_symptoms"
    assert reply.startswith("Dat kan gevaarlijk zijn. Bel nu meteen 112.")
    assert agent.state.stage is Stage.ESCALATED


async def test_a_tool_outside_its_stage_changes_nothing(
    make: Make, session_factory: Factory
) -> None:
    agent, llm = make(
        [
            calls("cancel", appointment="A1"),
            text("Natuurlijk. Mag ik eerst uw telefoonnummer, geboortedatum en achternaam?"),
        ]
    )
    await agent.start()
    reply = await agent.reply("Annuleer de afspraak van Jan Pieters")
    assert reply.startswith("Natuurlijk.")
    tool_result = next(m for m in llm.requests[1].messages if m.role == "tool")
    assert tool_result.result is not None
    assert tool_result.result["error"].startswith("not_allowed_now")
    async with session_factory() as session:
        assert "cancelled" not in (await session.scalars(select(Appointment.status))).all()


class DownLLM:
    async def complete(
        self,
        *,
        system: str,
        messages: Sequence[Message],
        tools: Sequence[ToolSpec],
        require_tool: str | None = None,
    ) -> LLMReply:
        raise LLMUnavailable("503")


async def test_llm_outage_gives_a_fixed_reply(
    session_factory: Factory, knowledge_file: Path, now: datetime
) -> None:
    agent = Receptionist(
        DownLLM(), session_factory, load_knowledge(knowledge_file), clock=lambda: now
    )
    await agent.start()
    reply = await agent.reply("Hallo, ik wil een afspraak maken")
    assert reply == "Sorry, ik heb een technisch probleem. Wilt u het zo meteen opnieuw proberen?"


async def test_unfinished_call_is_logged_as_abandoned(make: Make, session_factory: Factory) -> None:
    agent, _ = make([calls("set_intent", intent="book")])
    await agent.start()
    await agent.reply("Ik wil een afspraak")
    await agent.finish()
    await agent.finish()  # safe twice
    async with session_factory() as session:
        conversation = (await session.scalars(select(Conversation))).one()
    assert conversation.outcome == "abandoned"
