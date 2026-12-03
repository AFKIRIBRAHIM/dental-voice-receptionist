"""Conversation state: what the code knows, separate from what the LLM says."""

from dataclasses import dataclass, field
from datetime import date
from enum import StrEnum
from typing import Literal

from receptionist.agent.llm import Message
from receptionist.domain.phone import Phone
from receptionist.knowledge import Lang
from receptionist.services.booking import AppointmentView, Slot
from receptionist.services.patients import VerifiedPatient


class Stage(StrEnum):
    INTENT = "intent"  # what does the caller want?
    IDENTIFY = "identify"  # who is the caller? (only when the task needs it)
    TASK = "task"  # choose a time or an appointment
    CONFIRM = "confirm"  # the code read back a summary and waits for yes or no
    ESCALATED = "escalated"  # a colleague takes over
    ENDED = "ended"


class Intent(StrEnum):
    BOOK = "book"
    RESCHEDULE = "reschedule"
    CANCEL = "cancel"
    CHECK = "check"


@dataclass(frozen=True)
class NewPatient:
    first_name: str
    last_name: str
    phone: Phone
    date_of_birth: date


@dataclass(frozen=True)
class Pending:
    """A change that waits for the caller's yes. Nothing is written before that."""

    kind: Literal["register", "book", "reschedule", "cancel"]
    new_patient: NewPatient | None = None
    slot: Slot | None = None
    appointment: AppointmentView | None = None
    reason: str | None = None


@dataclass
class State:
    language: Lang = "nl"
    stage: Stage = Stage.INTENT
    intent: Intent | None = None
    patient: VerifiedPatient | None = None
    urgent: bool = False  # triage said urgent: emergency slots are allowed
    failed_verifications: int = 0
    invalid_phones: int = 0
    # Short tokens the LLM uses instead of times and ids it could get wrong or invent.
    slots: dict[str, Slot] = field(default_factory=dict)
    appointments: dict[str, AppointmentView] = field(default_factory=dict)
    pending: Pending | None = None
    # What was done, for the summary at the end: (kind, sentence) pairs.
    done: list[tuple[str, str]] = field(default_factory=list)
    callback_phone: str | None = None  # set when a colleague will call back
    history: list[Message] = field(default_factory=list)

    def add_slot(self, slot: Slot) -> str:
        token = f"S{len(self.slots) + 1}"
        self.slots[token] = slot
        return token
