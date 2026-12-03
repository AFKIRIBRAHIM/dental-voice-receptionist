"""The tools the LLM may call. The LLM proposes; these functions check and decide.

Each tool is allowed only in certain stages. When a tool's result fixes what to say next
(a read-back, a confirmation, an emergency), it returns that text (`say`): the turn ends there,
without a second LLM call. Otherwise the LLM gets the result and words the reply.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from receptionist.agent.llm import ToolCall, ToolSpec
from receptionist.agent.state import Intent, NewPatient, Pending, Stage, State
from receptionist.agent.templates import join_list, say
from receptionist.config import CLINIC_TZ
from receptionist.domain.dates import parse_birth_date, say_date, say_when
from receptionist.domain.names import parse_name, spell_out
from receptionist.domain.phone import Phone, PhoneError, parse_phone
from receptionist.domain.triage import Symptom, Urgency, triage
from receptionist.knowledge import Knowledge
from receptionist.services import booking, callbacks, clinic_info, patients
from receptionist.services.booking import AppointmentView, BookingError, Problem

MAX_FAILED_VERIFICATIONS = 2
MAX_INVALID_PHONES = 2


@dataclass
class Outcome:
    result: dict[str, Any]
    say: str | None = None  # a fixed reply that ends the turn


@dataclass
class Context:
    state: State
    db: async_sessionmaker[AsyncSession]
    knowledge: Knowledge
    now: datetime
    conversation_id: int | None = None


type Handler = Callable[[Context, Any], Awaitable[Outcome]]


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    args: type[BaseModel]
    handler: Handler
    stages: frozenset[Stage]


TOOLS: dict[str, Tool] = {}
ACTIVE = frozenset({Stage.INTENT, Stage.IDENTIFY, Stage.TASK, Stage.CONFIRM})
ANY = ACTIVE | {Stage.ESCALATED}


def tool(
    name: str, description: str, args: type[BaseModel], stages: frozenset[Stage]
) -> Callable[[Handler], Handler]:
    def register(handler: Handler) -> Handler:
        TOOLS[name] = Tool(name, description, args, handler, stages)
        return handler

    return register


# --- argument models ------------------------------------------------------------------------


class NoArgs(BaseModel):
    pass


class SetIntentArgs(BaseModel):
    intent: Literal["book", "reschedule", "cancel", "check"]


class LookupArgs(BaseModel):
    phone: str = Field(description="The phone number, digits as the caller said them.")
    last_name: str
    date_of_birth: str = Field(description="YYYY-MM-DD")


class RegisterArgs(BaseModel):
    first_name: str
    last_name: str = Field(
        description="As the caller said or spelled it. The code spells it back for confirmation."
    )
    phone: str = Field(description="The phone number, digits as the caller said them.")
    date_of_birth: str = Field(description="YYYY-MM-DD")


class FindSlotsArgs(BaseModel):
    appointment_type: str = Field(description="One of the appointment type codes.")
    date_from: str = Field(default="", description="YYYY-MM-DD, or empty for as soon as possible.")
    date_to: str = Field(default="", description="YYYY-MM-DD, or empty.")
    part_of_day: Literal["morning", "afternoon", "any"] = "any"


class BookArgs(BaseModel):
    slot: str = Field(description="A slot token from find_slots, e.g. S1.")
    reason: str = Field(default="", description="Short reason for the visit, if given.")


class RescheduleArgs(BaseModel):
    appointment: str = Field(description="An appointment token, e.g. A1.")
    slot: str = Field(description="A slot token from find_slots, e.g. S1.")


class CancelArgs(BaseModel):
    appointment: str = Field(description="An appointment token, e.g. A1.")


class ConfirmArgs(BaseModel):
    answer: Literal["yes", "no"]


SymptomName = Literal[
    "breathing_difficulty",
    "swallowing_difficulty",
    "swelling_spreading",
    "uncontrolled_bleeding",
    "head_injury",
    "fever_with_swelling",
    "severe_pain",
    "broken_tooth",
    "knocked_out_tooth",
    "lost_filling",
    "swelling",
    "bleeding_after_extraction",
    "mild_pain",
    "other",
]


class SymptomsArgs(BaseModel):
    symptoms: list[SymptomName] = Field(
        min_length=1,
        description="Only symptoms the caller actually has (not ones they deny). "
        "swelling_spreading = towards eye, neck or throat.",
    )


class EscalateArgs(BaseModel):
    reason: Literal["caller_request", "upset", "confused", "other"]
    note: str = Field(default="", description="One short sentence for the colleague.")
    phone: str = Field(default="", description="Only if the caller is not identified yet.")


class InfoArgs(BaseModel):
    topic: clinic_info.Topic


# --- helpers ----------------------------------------------------------------------------------


def _items(appointments: list[AppointmentView], state: State) -> list[str]:
    lang = state.language
    return [
        say("appointment_item", lang, type=a.type_name(lang), when=say_when(a.starts_at, lang))
        for a in appointments
    ]


def _spoken_phone(e164: str) -> str:
    phone = parse_phone(e164)
    return phone.spoken if isinstance(phone, Phone) else e164


async def _callback(
    ctx: Context,
    *,
    reason: str,
    urgency: callbacks.Urgency,
    phone: Phone | None = None,
    note: str | None = None,
) -> str | None:
    """Ask a colleague to call back. Returns the number to read out, or None without a number."""
    state = ctx.state
    e164 = phone.e164 if phone else state.patient.phone_e164 if state.patient else None
    if e164 is None:
        return None
    async with ctx.db.begin() as session:
        await callbacks.request_callback(
            session,
            phone_e164=e164,
            reason=reason,
            urgency=urgency,
            name=f"{state.patient.first_name} {state.patient.last_name}" if state.patient else None,
            note=note,
            patient_id=state.patient.id if state.patient else None,
            conversation_id=ctx.conversation_id,
        )
    spoken = _spoken_phone(e164)
    state.callback_phone = spoken
    state.done.append(("callback", say("done_callback", state.language, phone=spoken)))
    return spoken


def _parse_iso(value: str) -> date | None:
    try:
        return date.fromisoformat(value) if value else None
    except ValueError:
        return None


# --- intent and identification ----------------------------------------------------------------


@tool(
    "set_intent",
    "Call when the caller wants to book, move (reschedule), cancel or check an appointment.",
    SetIntentArgs,
    frozenset({Stage.INTENT, Stage.IDENTIFY, Stage.TASK}),
)
async def set_intent(ctx: Context, args: SetIntentArgs) -> Outcome:
    state = ctx.state
    state.intent = Intent(args.intent)
    state.pending = None
    if state.patient:
        return await _after_identified(ctx)
    state.stage = Stage.IDENTIFY
    key = "ask_identity_book" if state.intent is Intent.BOOK else "ask_identity"
    return Outcome({"stage": state.stage}, say(key, state.language))


# After identification the LLM continues, so it can use what the caller already said
# ("a cleaning next Monday") instead of a fixed question that asks for it again.
NEXT_BOOK = (
    "Thank the caller by first name. If they already said what the visit is for and when suits "
    "them, call find_slots now; otherwise ask only for what is missing."
)
NEXT_URGENT = "Call find_slots with appointment_type 'emergency' now."


async def _after_identified(ctx: Context) -> Outcome:
    """The caller is known: go on with what they wanted."""
    state = ctx.state
    lang = state.language
    assert state.patient is not None  # noqa: S101 - only called after verification
    name = state.patient.first_name
    if state.intent is Intent.BOOK or state.intent is None:
        state.stage = Stage.TASK
        return Outcome({"caller": name, "next": NEXT_URGENT if state.urgent else NEXT_BOOK})

    async with ctx.db() as session:
        upcoming = await booking.upcoming(session, ctx.now, state.patient)
    state.appointments = {f"A{i}": a for i, a in enumerate(upcoming, start=1)}
    tokens = {t: item for t, item in zip(state.appointments, _items(upcoming, state), strict=True)}

    if not upcoming:
        state.stage = Stage.INTENT
        text = f"{say('no_appointments', lang, name=name)} {say('anything_else', lang)}"
        return Outcome({"appointments": {}}, text)
    if state.intent is Intent.CHECK:
        state.stage = Stage.INTENT
        listing = join_list(list(tokens.values()), lang)
        text = say("your_appointments", lang, name=name, list=listing)
        text += " " + say("anything_else", lang)
        return Outcome({"appointments": tokens}, text)
    if state.intent is Intent.CANCEL and len(upcoming) == 1:
        return _ask_cancel(ctx, upcoming[0])
    state.stage = Stage.TASK
    which = (
        "If the caller already said which appointment, use it; otherwise ask which one."
        if len(upcoming) > 1
        else "Mention the appointment."
    )
    action = (
        "Then call cancel with its token."
        if state.intent is Intent.CANCEL
        else "If they already said when suits them, call find_slots now with the same "
        "appointment type; otherwise ask when they would like to come instead."
    )
    return Outcome({"caller": name, "appointments": tokens, "next": f"{which} {action}"})


def _phone_or_problem(ctx: Context, text: str) -> Phone | Outcome:
    state = ctx.state
    phone = parse_phone(text)
    if isinstance(phone, Phone):
        return phone
    state.invalid_phones += 1
    if state.invalid_phones >= MAX_INVALID_PHONES:
        state.stage = Stage.ESCALATED
        return Outcome({"error": "phone_invalid_twice"}, say("phone_give_up", state.language))
    key = {
        PhoneError.TOO_SHORT: "phone_too_short",
        PhoneError.TOO_LONG: "phone_too_long",
        PhoneError.FOREIGN: "phone_foreign",
    }.get(phone, "phone_invalid")
    return Outcome({"error": f"phone_{phone}"}, say(key, state.language))


@tool(
    "lookup_patient",
    "Identify an existing patient. Needs phone number, date of birth and last name.",
    LookupArgs,
    frozenset({Stage.IDENTIFY}),
)
async def lookup_patient(ctx: Context, args: LookupArgs) -> Outcome:
    state = ctx.state
    lang = state.language
    phone = _phone_or_problem(ctx, args.phone)
    if isinstance(phone, Outcome):
        return phone
    born = parse_birth_date(args.date_of_birth, ctx.now.date())
    if born is None:
        return Outcome({"error": "date_unclear"}, say("date_unclear", lang))
    last_name = parse_name(args.last_name)
    if last_name is None:
        return Outcome({"error": "name_unclear"}, say("name_unclear", lang))

    async with ctx.db() as session:
        patient = await patients.verify(session, phone, last_name, born)
    if patient is None:
        state.failed_verifications += 1
        # The result never says which detail was wrong.
        if state.failed_verifications >= MAX_FAILED_VERIFICATIONS:
            spoken = await _callback(
                ctx, reason="verification_failed", urgency=callbacks.Urgency.NORMAL, phone=phone
            )
            state.stage = Stage.ESCALATED
            return Outcome({"verified": False}, say("not_found_twice", lang, phone=spoken))
        key = "not_found_book" if state.intent is Intent.BOOK else "not_found"
        return Outcome({"verified": False}, say(key, lang))
    state.patient = patient
    return await _after_identified(ctx)


@tool(
    "register_patient",
    "Register a NEW patient who wants to book. The code reads the details back.",
    RegisterArgs,
    frozenset({Stage.IDENTIFY}),
)
async def register_patient(ctx: Context, args: RegisterArgs) -> Outcome:
    state = ctx.state
    lang = state.language
    if state.intent is not Intent.BOOK:
        return Outcome({"error": "only_for_booking"})
    phone = _phone_or_problem(ctx, args.phone)
    if isinstance(phone, Outcome):
        return phone
    born = parse_birth_date(args.date_of_birth, ctx.now.date())
    if born is None:
        return Outcome({"error": "date_unclear"}, say("date_unclear", lang))
    first_name = parse_name(args.first_name)
    last_name = parse_name(args.last_name)
    if first_name is None or last_name is None:
        return Outcome({"error": "name_unclear"}, say("name_unclear", lang))
    new = NewPatient(first_name, last_name, phone, born)
    state.pending = Pending("register", new_patient=new)
    state.stage = Stage.CONFIRM
    return Outcome(
        {"stage": state.stage},
        say(
            "confirm_register",
            lang,
            first_name=first_name,
            last_name=last_name,
            spelled=spell_out(last_name, lang),
            born=say_date(born, lang),
            phone=phone.spoken,
        ),
    )


# --- the task -----------------------------------------------------------------------------------


@tool(
    "find_slots",
    "Find free times for an appointment type. Offer the times from the result to the caller.",
    FindSlotsArgs,
    frozenset({Stage.TASK}),
)
async def find_slots(ctx: Context, args: FindSlotsArgs) -> Outcome:
    state = ctx.state
    lang = state.language
    if state.intent not in (Intent.BOOK, Intent.RESCHEDULE):
        return Outcome({"error": "not_booking"})
    today = ctx.now.astimezone(CLINIC_TZ).date()
    date_from, date_to = _parse_iso(args.date_from), _parse_iso(args.date_to)
    # Refuse rather than guess: the model must correct a wrong date (e.g. the wrong year).
    if any(d is not None and d < today for d in (date_from, date_to)):
        return Outcome({"error": f"date_in_past: today is {today.isoformat()}"})
    async with ctx.db() as session:
        try:
            appointment_type = await booking.get_type(session, args.appointment_type)
        except BookingError as e:
            return Outcome({"error": e.code})
        if appointment_type.urgent and not state.urgent:
            return Outcome({"error": "urgent_needs_symptoms: call report_symptoms first"})
        slots = await booking.find_slots(
            session,
            ctx.now,
            args.appointment_type,
            date_from=date_from,
            date_to=date_to,
            part_of_day=None if args.part_of_day == "any" else args.part_of_day,
        )
    if not slots:
        if appointment_type.urgent:
            spoken = await _callback(ctx, reason="urgent_no_slot", urgency=callbacks.Urgency.HIGH)
            state.stage = Stage.ESCALATED
            return Outcome({"slots": []}, say("urgent_no_slot", lang, phone=spoken))
        return Outcome({"slots": [], "hint": "No free times then. Ask for another day or time."})
    offered = [
        {
            "slot": state.add_slot(s),
            "when": say_when(s.starts_at, lang),
            "dentist": s.dentist_name,
        }
        for s in slots
    ]
    return Outcome({"slots": offered, "type": appointment_type.name_en})


def _slot(ctx: Context, token: str) -> booking.Slot | None:
    return ctx.state.slots.get(token.strip().upper())


def _appointment(ctx: Context, token: str) -> AppointmentView | None:
    return ctx.state.appointments.get(token.strip().upper())


@tool(
    "book",
    "Propose booking one of the offered slots. The code reads back a summary for confirmation.",
    BookArgs,
    frozenset({Stage.TASK}),
)
async def book(ctx: Context, args: BookArgs) -> Outcome:
    state = ctx.state
    lang = state.language
    slot = _slot(ctx, args.slot)
    if state.intent is not Intent.BOOK:
        return Outcome({"error": "not_booking"})
    if slot is None:
        return Outcome({"error": "unknown_slot: use a token from find_slots"})
    async with ctx.db() as session:
        appointment_type = await booking.get_type(session, slot.type_code)
    type_label = appointment_type.name_en if lang == "en" else appointment_type.name_nl
    state.pending = Pending("book", slot=slot, reason=args.reason or None)
    state.stage = Stage.CONFIRM
    return Outcome(
        {"stage": state.stage},
        say(
            "confirm_book",
            lang,
            type=type_label,
            dentist=slot.dentist_name,
            when=say_when(slot.starts_at, lang),
        ),
    )


@tool(
    "reschedule",
    "Propose moving an appointment to one of the offered slots.",
    RescheduleArgs,
    frozenset({Stage.TASK}),
)
async def reschedule(ctx: Context, args: RescheduleArgs) -> Outcome:
    state = ctx.state
    lang = state.language
    appointment, slot = _appointment(ctx, args.appointment), _slot(ctx, args.slot)
    if state.intent is not Intent.RESCHEDULE:
        return Outcome({"error": "not_rescheduling"})
    if appointment is None or slot is None:
        return Outcome({"error": "unknown_token: use tokens from the tool results"})
    if slot.type_code != appointment.type_code:
        return Outcome({"error": f"type_mismatch: search slots for '{appointment.type_code}'"})
    state.pending = Pending("reschedule", slot=slot, appointment=appointment)
    state.stage = Stage.CONFIRM
    return Outcome(
        {"stage": state.stage},
        say(
            "confirm_reschedule",
            lang,
            type=appointment.type_name(lang),
            old=say_when(appointment.starts_at, lang),
            new=say_when(slot.starts_at, lang),
            dentist=slot.dentist_name,
        ),
    )


def _ask_cancel(ctx: Context, appointment: AppointmentView) -> Outcome:
    state = ctx.state
    lang = state.language
    policy = ctx.knowledge.policies.cancellation
    late = (appointment.starts_at - ctx.now).total_seconds() < policy.notice_hours * 3600
    text = say(
        "confirm_cancel",
        lang,
        type=appointment.type_name(lang),
        when=say_when(appointment.starts_at, lang),
    )
    if late:
        text += say("late_cancel_note", lang, hours=policy.notice_hours, fee=policy.late_fee_eur)
    state.pending = Pending("cancel", appointment=appointment)
    state.stage = Stage.CONFIRM
    return Outcome({"stage": state.stage, "late": late}, text)


@tool("cancel", "Propose cancelling an appointment.", CancelArgs, frozenset({Stage.TASK}))
async def cancel(ctx: Context, args: CancelArgs) -> Outcome:
    appointment = _appointment(ctx, args.appointment)
    if ctx.state.intent is not Intent.CANCEL:
        return Outcome({"error": "not_cancelling"})
    if appointment is None:
        return Outcome({"error": "unknown_appointment: use a token from the tool results"})
    return _ask_cancel(ctx, appointment)


@tool(
    "confirm",
    "The caller's answer to the summary that was just read back.",
    ConfirmArgs,
    frozenset({Stage.CONFIRM}),
)
async def confirm(ctx: Context, args: ConfirmArgs) -> Outcome:
    state = ctx.state
    lang = state.language
    pending = state.pending
    if pending is None:  # impossible in this stage, but never write without a pending change
        state.stage = Stage.TASK
        return Outcome({"error": "nothing_to_confirm"})
    state.pending = None
    if args.answer == "no":
        if pending.kind == "register":
            # The read-back was wrong: now ask the caller to spell (ADR 8).
            state.stage = Stage.IDENTIFY
            return Outcome({"confirmed": False}, say("register_declined", lang))
        state.stage = Stage.TASK
        return Outcome({"confirmed": False}, say("declined", lang))

    if pending.kind == "register":
        new = pending.new_patient
        assert new is not None  # noqa: S101
        async with ctx.db.begin() as session:
            state.patient = await patients.register(
                session,
                first_name=new.first_name,
                last_name=new.last_name,
                phone=new.phone,
                date_of_birth=new.date_of_birth,
                language=lang,
            )
        state.stage = Stage.TASK
        return Outcome({"registered": True, "next": NEXT_URGENT if state.urgent else NEXT_BOOK})

    assert state.patient is not None  # noqa: S101 - TASK is only reachable when identified
    try:
        async with ctx.db.begin() as session:
            if pending.kind == "book":
                assert pending.slot is not None  # noqa: S101
                done = await booking.book(
                    session, ctx.now, state.patient, pending.slot, pending.reason
                )
                key, when = "booked", done.starts_at
            elif pending.kind == "reschedule":
                assert pending.slot is not None and pending.appointment is not None  # noqa: S101
                done = await booking.reschedule(
                    session, ctx.now, state.patient, pending.appointment.id, pending.slot
                )
                key, when = "rescheduled", done.starts_at
            else:
                assert pending.appointment is not None  # noqa: S101
                result = await booking.cancel(
                    session,
                    ctx.now,
                    state.patient,
                    pending.appointment.id,
                    ctx.knowledge.policies.cancellation.notice_hours,
                )
                done, key, when = result.appointment, "cancelled", result.appointment.starts_at
    except BookingError as e:
        state.stage = Stage.TASK
        if pending.slot is not None:
            state.slots = {t: s for t, s in state.slots.items() if s != pending.slot}
        if e.code in (Problem.SLOT_TAKEN, Problem.PATIENT_BUSY, "too_soon", "in_past"):
            return Outcome({"error": e.code}, say("slot_gone", lang))
        return Outcome({"error": e.code})

    state.stage = Stage.INTENT
    state.slots = {}
    state.done.append(
        (
            pending.kind,
            say(f"done_{pending.kind}", lang, type=done.type_name(lang), when=say_when(when, lang)),
        )
    )
    return Outcome({"done": pending.kind}, say(key, lang, when=say_when(when, lang)))


# --- always available ---------------------------------------------------------------------------


@tool(
    "report_symptoms",
    "Call whenever the caller mentions pain, damage, swelling, bleeding, fever or breathing "
    "problems. The code decides how urgent it is.",
    SymptomsArgs,
    ACTIVE,
)
async def report_symptoms(ctx: Context, args: SymptomsArgs) -> Outcome:
    state = ctx.state
    lang = state.language
    urgency = triage(Symptom(s) for s in args.symptoms)
    if urgency is Urgency.LIFE_THREATENING:
        # The caller reported the sign: say it directly, not "if you have ...".
        text = ctx.knowledge.emergency.life_threatening.call_now.get(lang)
        spoken = await _callback(
            ctx,
            reason="life_threatening",
            urgency=callbacks.Urgency.HIGH,
            note=", ".join(args.symptoms),
        )
        if spoken:
            text += say("callback_too", lang, phone=spoken)
        state.stage = Stage.ESCALATED
        state.pending = None
        return Outcome({"urgency": urgency}, text)
    if urgency is Urgency.URGENT:
        state.urgent = True
        state.intent = Intent.BOOK
        state.pending = None
        if state.patient is None:
            state.stage = Stage.IDENTIFY
            return Outcome({"urgency": urgency}, say("urgent_identify", lang))
        state.stage = Stage.TASK
        return Outcome({"urgency": urgency, "next": NEXT_URGENT})
    return Outcome({"urgency": urgency, "next": "Not urgent: offer a normal appointment."})


@tool(
    "escalate",
    "A colleague calls the caller back: when they ask for a person, are upset, or you are stuck.",
    EscalateArgs,
    ACTIVE,
)
async def escalate(ctx: Context, args: EscalateArgs) -> Outcome:
    state = ctx.state
    phone: Phone | None = None
    if state.patient is None:
        parsed = parse_phone(args.phone)
        if not isinstance(parsed, Phone):
            return Outcome({"error": "need_phone: ask for a Belgian or Dutch phone number"})
        phone = parsed
    spoken = await _callback(
        ctx,
        reason=args.reason,
        urgency=callbacks.Urgency.NORMAL,
        phone=phone,
        note=args.note or None,
    )
    state.stage = Stage.ESCALATED
    state.pending = None
    return Outcome({"escalated": True}, say("escalated", state.language, phone=spoken))


@tool(
    "get_clinic_info",
    "Facts about the clinic. The ONLY source for hours, address, services, prices, insurance, "
    "policies and emergency information.",
    InfoArgs,
    ANY,
)
async def get_clinic_info(ctx: Context, args: InfoArgs) -> Outcome:
    async with ctx.db() as session:
        facts = await clinic_info.clinic_info(
            session,
            ctx.knowledge,
            args.topic,
            ctx.state.language,
            ctx.now.astimezone(CLINIC_TZ).date(),
        )
    return Outcome(facts)


@tool(
    "off_topic",
    "Call for any question that is not about the practice, dental care or appointments.",
    NoArgs,
    ANY,
)
async def off_topic(ctx: Context, args: NoArgs) -> Outcome:
    return Outcome({}, say("off_topic", ctx.state.language))


@tool("end_call", "Call when the caller says goodbye or has nothing else.", NoArgs, ANY)
async def end_call(ctx: Context, args: NoArgs) -> Outcome:
    state = ctx.state
    lang = state.language
    state.stage = Stage.ENDED
    state.pending = None
    if state.done:
        recap = join_list([sentence for _, sentence in state.done], lang)
        return Outcome({}, say("recap_goodbye", lang, recap=recap))
    return Outcome({}, say("goodbye", lang))


# --- running tools ------------------------------------------------------------------------------


def available(state: State) -> list[Tool]:
    tools = [t for t in TOOLS.values() if state.stage in t.stages]
    if state.intent is not Intent.BOOK:
        tools = [t for t in tools if t.name != "register_patient"]
    return tools


def specs(tools: list[Tool]) -> list[ToolSpec]:
    return [
        ToolSpec(
            name=t.name,
            description=t.description,
            parameters=_inline_refs(t.args.model_json_schema()),
        )
        for t in tools
    ]


async def run(call: ToolCall, ctx: Context) -> Outcome:
    """Run one tool call. Not allowed, unknown or malformed calls become error results."""
    known = TOOLS.get(call.name)
    if known is None:
        return Outcome({"error": f"unknown_tool {call.name}"})
    if known not in available(ctx.state):
        return Outcome({"error": f"not_allowed_now (stage {ctx.state.stage})"})
    try:
        args = known.args.model_validate(call.args)
    except ValidationError as e:
        return Outcome({"error": "invalid_arguments", "details": e.errors(include_url=False)[:3]})
    return await known.handler(ctx, args)


def _inline_refs(schema: dict[str, Any]) -> dict[str, Any]:
    """Resolve $ref/$defs and drop titles: simpler schemas for every provider."""
    defs = schema.pop("$defs", {})

    def resolve(node: Any) -> Any:
        if isinstance(node, dict):
            if "$ref" in node:
                return resolve(defs[node["$ref"].rsplit("/", 1)[-1]])
            return {k: resolve(v) for k, v in node.items() if k != "title"}
        if isinstance(node, list):
            return [resolve(v) for v in node]
        return node

    resolved: dict[str, Any] = resolve(schema)
    return resolved
