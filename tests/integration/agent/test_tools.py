"""Tools against Postgres: stage gating, rules, templates and what ends up in the database."""

from datetime import datetime
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from receptionist.agent import tools
from receptionist.agent.llm import ToolCall
from receptionist.agent.state import Intent, Stage, State
from receptionist.db.models import Appointment, CallbackRequest, Patient
from receptionist.knowledge import load_knowledge

pytestmark = pytest.mark.usefixtures("seeded")
Factory = async_sessionmaker[AsyncSession]
JAN = {"phone": "0470 11 22 33", "last_name": "Pieters", "date_of_birth": "1985-03-12"}


@pytest.fixture
def ctx(session_factory: Factory, knowledge_file: Path, now: datetime) -> tools.Context:
    return tools.Context(State(language="en"), session_factory, load_knowledge(knowledge_file), now)


async def call(ctx: tools.Context, name: str, **args: Any) -> tools.Outcome:
    return await tools.run(ToolCall(id="t", name=name, args=args), ctx)


async def identify_jan(ctx: tools.Context, intent: str) -> tools.Outcome:
    await call(ctx, "set_intent", intent=intent)
    return await call(ctx, "lookup_patient", **JAN)


async def test_tools_are_refused_outside_their_stage(ctx: tools.Context) -> None:
    outcome = await call(ctx, "lookup_patient", **JAN)
    assert outcome.result["error"].startswith("not_allowed_now")
    assert ctx.state.patient is None


async def test_malformed_arguments_are_refused(ctx: tools.Context) -> None:
    outcome = await call(ctx, "set_intent", intent="steal")
    assert outcome.result["error"] == "invalid_arguments"


async def test_booking_asks_for_identity_first(ctx: tools.Context) -> None:
    outcome = await call(ctx, "set_intent", intent="book")
    assert ctx.state.stage is Stage.IDENTIFY
    assert outcome.say is not None and "name, phone number and date of birth" in outcome.say


async def test_short_phone_number_is_refused_then_escalated(ctx: tools.Context) -> None:
    await call(ctx, "set_intent", intent="book")
    first = await call(ctx, "lookup_patient", **(JAN | {"phone": "0479 1234"}))
    assert first.say == "That number seems too short. Could you give it again, digit by digit?"
    second = await call(ctx, "lookup_patient", **(JAN | {"phone": "0479 1234"}))
    assert ctx.state.stage is Stage.ESCALATED
    assert second.say is not None and "call back during opening hours" in second.say


async def test_two_failed_verifications_lead_to_a_callback(
    ctx: tools.Context, session_factory: Factory
) -> None:
    await call(ctx, "set_intent", intent="cancel")
    wrong = JAN | {"date_of_birth": "1985-03-13"}
    first = await call(ctx, "lookup_patient", **wrong)
    assert first.result == {"verified": False}  # never says which detail was wrong
    second = await call(ctx, "lookup_patient", **wrong)
    assert ctx.state.stage is Stage.ESCALATED
    assert second.say is not None and "0470 11 22 33" in second.say
    async with session_factory() as session:
        request = (await session.scalars(select(CallbackRequest))).one()
    assert (request.reason, request.phone_e164) == ("verification_failed", "+32470112233")


async def test_cancel_reads_back_and_writes_only_after_yes(
    ctx: tools.Context, session_factory: Factory
) -> None:
    outcome = await identify_jan(ctx, "cancel")
    # Jan has one appointment: the code asks right away.
    assert ctx.state.stage is Stage.CONFIRM
    assert outcome.say == "Shall I cancel your check-up on Friday 11 December at 10:00?"
    async with session_factory() as session:
        assert (await session.scalars(select(Appointment.status))).all().count("cancelled") == 0

    done = await call(ctx, "confirm", answer="yes")
    assert done.say == "Done, it's cancelled. Anything else I can help with?"
    async with session_factory() as session:
        assert (await session.scalars(select(Appointment.status))).all().count("cancelled") == 1
    ending = await call(ctx, "end_call")
    assert ending.say == (
        "To sum up: your check-up on Friday 11 December at 10:00 is cancelled. "
        "Thanks for calling, goodbye!"
    )


async def test_no_means_no_change(ctx: tools.Context, session_factory: Factory) -> None:
    await identify_jan(ctx, "cancel")
    outcome = await call(ctx, "confirm", answer="no")
    assert ctx.state.stage is Stage.TASK
    assert outcome.say == "No problem. What would you like to change?"
    async with session_factory() as session:
        assert "cancelled" not in (await session.scalars(select(Appointment.status))).all()


async def test_book_an_offered_slot(ctx: tools.Context, session_factory: Factory) -> None:
    await identify_jan(ctx, "book")
    found = await call(ctx, "find_slots", appointment_type="cleaning", part_of_day="afternoon")
    first = found.result["slots"][0]
    assert first == {
        "slot": "S1",
        "when": "Monday 7 December at 13:30",
        "dentist": "Dr. An Peeters",
    }
    assert found.say is None  # the LLM words the offer

    invented = await call(ctx, "book", slot="S9")
    assert invented.result["error"].startswith("unknown_slot")

    proposed = await call(ctx, "book", slot="S1")
    assert proposed.say == (
        "So that's a cleaning with Dr. An Peeters on Monday 7 December at 13:30. Shall I book it?"
    )
    await call(ctx, "confirm", answer="yes")
    assert ctx.state.patient is not None
    async with session_factory() as session:
        types = await session.scalars(
            select(Appointment.type_code).where(Appointment.patient_id == ctx.state.patient.id)
        )
        assert sorted(types) == ["checkup", "cleaning"]


async def test_register_spells_the_name_back(ctx: tools.Context, session_factory: Factory) -> None:
    await call(ctx, "set_intent", intent="book")
    outcome = await call(
        ctx,
        "register_patient",
        first_name="Jan",
        last_name="Pietersen",  # not spelled by the caller: the code spells it back
        phone="0471 23 45 67",
        date_of_birth="1990-02-01",
    )
    assert outcome.say == (
        "Let me check: Jan Pietersen, that's P, I, E, T, E, R, S, E, N. Born 1 February 1990, "
        "phone 0471 23 45 67. Is that all correct?"
    )
    await call(ctx, "confirm", answer="yes")
    assert ctx.state.stage is Stage.TASK
    async with session_factory() as session:
        assert await session.scalar(select(Patient).where(Patient.last_name == "Pietersen"))


async def test_urgent_slots_need_triage(ctx: tools.Context) -> None:
    await identify_jan(ctx, "book")
    refused = await call(ctx, "find_slots", appointment_type="emergency")
    assert refused.result["error"].startswith("urgent_needs_symptoms")

    await call(ctx, "report_symptoms", symptoms=["broken_tooth"])
    assert ctx.state.urgent
    found = await call(ctx, "find_slots", appointment_type="emergency")
    assert found.result["slots"][0]["when"] == "Monday 7 December at 09:00"


async def test_life_threatening_gives_112_from_the_knowledge_file(
    ctx: tools.Context, session_factory: Factory
) -> None:
    await identify_jan(ctx, "book")
    outcome = await call(ctx, "report_symptoms", symptoms=["swelling_spreading", "severe_pain"])
    assert ctx.state.stage is Stage.ESCALATED
    assert outcome.say is not None
    assert outcome.say.startswith("That can be dangerous. Please call 112 now.")
    async with session_factory() as session:
        request = (await session.scalars(select(CallbackRequest))).one()
    assert request.urgency == "high"


async def test_urgent_caller_without_identity_is_asked_for_it(ctx: tools.Context) -> None:
    outcome = await call(ctx, "report_symptoms", symptoms=["lost_filling"])
    assert ctx.state.stage is Stage.IDENTIFY
    assert ctx.state.intent is Intent.BOOK
    assert outcome.say is not None and outcome.say.startswith("That sounds painful.")


async def test_off_topic_is_always_the_same_answer(ctx: tools.Context) -> None:
    first = await call(ctx, "off_topic")
    second = await call(ctx, "off_topic")
    assert first.say == second.say
    assert first.say is not None and "only help with questions about our practice" in first.say


async def test_check_lists_appointments_in_dutch(ctx: tools.Context) -> None:
    ctx.state.language = "nl"
    outcome = await identify_jan(ctx, "check")
    assert outcome.say == (
        "Dank u, Jan. U hebt een controle op vrijdag 11 december om 10.00 uur. "
        "Kan ik u nog ergens mee helpen?"
    )
    assert ctx.state.stage is Stage.INTENT


async def test_dates_in_the_past_are_refused_not_guessed(ctx: tools.Context) -> None:
    await identify_jan(ctx, "book")
    outcome = await call(ctx, "find_slots", appointment_type="checkup", date_from="2025-12-10")
    assert outcome.result == {"error": "date_in_past: today is 2026-12-07"}


async def test_after_identification_the_llm_continues(ctx: tools.Context) -> None:
    """No fixed question here, so the LLM can reuse what the caller already said."""
    outcome = await identify_jan(ctx, "book")
    assert outcome.say is None
    assert ctx.state.stage is Stage.TASK
    assert "call find_slots now" in outcome.result["next"]


async def test_wrong_registration_read_back_asks_to_spell(ctx: tools.Context) -> None:
    await call(ctx, "set_intent", intent="book")
    await call(
        ctx,
        "register_patient",
        first_name="Jan",
        last_name="Jansens",
        phone="0471 23 45 67",
        date_of_birth="1990-02-01",
    )
    outcome = await call(ctx, "confirm", answer="no")
    assert ctx.state.stage is Stage.IDENTIFY
    assert outcome.say is not None and "spell your last name" in outcome.say
