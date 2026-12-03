"""Database tables.

GDPR markers in comments: [personal] = personal data, [health] = health data (GDPR art. 9).
"""

from datetime import date, datetime, time
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    MetaData,
    SmallInteger,
    String,
    Text,
    Time,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, ExcludeConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

# Stable constraint names, so migrations can refer to them.
NAMING = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}

APPOINTMENT_STATUSES = ("booked", "cancelled", "rescheduled")


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING)


def _created_at() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now())


class Dentist(Base):
    __tablename__ = "dentists"

    id: Mapped[int] = mapped_column(primary_key=True)
    display_name: Mapped[str] = mapped_column(String(100))  # staff name
    active: Mapped[bool] = mapped_column(default=True)


class OpeningHours(Base):
    """Several rows per weekday allow a lunch break. The only source of opening hours."""

    __tablename__ = "opening_hours"
    __table_args__ = (
        CheckConstraint("weekday BETWEEN 0 AND 6", name="weekday"),  # 0 = Monday
        CheckConstraint("opens < closes", name="opens_before_closes"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    weekday: Mapped[int] = mapped_column(SmallInteger)
    opens: Mapped[time] = mapped_column(Time)
    closes: Mapped[time] = mapped_column(Time)


class Closure(Base):
    """Days the clinic is closed, such as holidays. Both dates are included."""

    __tablename__ = "closures"
    __table_args__ = (CheckConstraint("start_date <= end_date", name="dates"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date] = mapped_column(Date)
    reason: Mapped[str] = mapped_column(String(100))


class AppointmentType(Base):
    __tablename__ = "appointment_types"
    __table_args__ = (CheckConstraint("duration_min > 0", name="duration"),)

    code: Mapped[str] = mapped_column(String(32), primary_key=True)
    duration_min: Mapped[int]
    name_en: Mapped[str] = mapped_column(String(60))
    name_nl: Mapped[str] = mapped_column(String(60))
    urgent: Mapped[bool] = mapped_column(default=False)


class Patient(Base):
    __tablename__ = "patients"
    __table_args__ = (CheckConstraint("language IN ('en', 'nl')", name="language"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    first_name: Mapped[str] = mapped_column(String(100))  # [personal]
    last_name: Mapped[str] = mapped_column(String(100))  # [personal]
    # Not unique: family members may share a number. E.164, e.g. +32470123456.
    phone_e164: Mapped[str] = mapped_column(String(16), index=True)  # [personal]
    date_of_birth: Mapped[date] = mapped_column(Date)  # [personal], only to verify identity
    language: Mapped[str] = mapped_column(String(2))
    # Invented seed patients: never send them an SMS or email.
    is_test: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = _created_at()


class Appointment(Base):
    __tablename__ = "appointments"
    __table_args__ = (
        CheckConstraint("starts_at < ends_at", name="times"),
        CheckConstraint(f"status IN {APPOINTMENT_STATUSES}", name="status"),
        # No double booking, even for two calls at the same moment: booked appointments of one
        # dentist may not overlap. Needs the btree_gist extension.
        ExcludeConstraint(
            ("dentist_id", "="),
            (func.tstzrange(text("starts_at"), text("ends_at")), "&&"),
            where=text("status = 'booked'"),
            using="gist",
            name="ex_appointments_no_overlap",
        ),
        Index("ix_appointments_patient_starts", "patient_id", "starts_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    patient_id: Mapped[int] = mapped_column(ForeignKey("patients.id"))
    dentist_id: Mapped[int] = mapped_column(ForeignKey("dentists.id"))
    type_code: Mapped[str] = mapped_column(ForeignKey("appointment_types.code"))  # [health]
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(16), default="booked")
    reason: Mapped[str | None] = mapped_column(String(200))  # [health]
    # Rescheduling creates a new row; the old one points to it.
    replaced_by_id: Mapped[int | None] = mapped_column(ForeignKey("appointments.id"))
    created_at: Mapped[datetime] = _created_at()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class Conversation(Base):
    """One call or chat. Deleted after `purge_after` together with its turns."""

    __tablename__ = "conversations"

    id: Mapped[int] = mapped_column(primary_key=True)
    channel: Mapped[str] = mapped_column(String(16))  # text, browser, phone
    language: Mapped[str] = mapped_column(String(2))
    patient_id: Mapped[int | None] = mapped_column(ForeignKey("patients.id"))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    outcome: Mapped[str | None] = mapped_column(String(32))
    summary: Mapped[str | None] = mapped_column(Text)  # [personal] [health]
    purge_after: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class ConversationTurn(Base):
    __tablename__ = "conversation_turns"

    id: Mapped[int] = mapped_column(primary_key=True)
    conversation_id: Mapped[int] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE"), index=True
    )
    seq: Mapped[int]
    role: Mapped[str] = mapped_column(String(16))  # caller, agent, tool
    text: Mapped[str] = mapped_column(Text)  # [personal] [health]: the raw transcript
    stage: Mapped[str] = mapped_column(String(16))
    tool_name: Mapped[str | None] = mapped_column(String(40))
    tool_args: Mapped[dict[str, Any] | None] = mapped_column(JSONB)  # masked
    latency_ms: Mapped[int | None]
    created_at: Mapped[datetime] = _created_at()


class CallbackRequest(Base):
    """An escalation: a colleague must call this person back."""

    __tablename__ = "callback_requests"

    id: Mapped[int] = mapped_column(primary_key=True)
    conversation_id: Mapped[int | None] = mapped_column(
        ForeignKey("conversations.id", ondelete="SET NULL")
    )
    patient_id: Mapped[int | None] = mapped_column(ForeignKey("patients.id"))
    name: Mapped[str | None] = mapped_column(String(200))  # [personal]
    phone_e164: Mapped[str] = mapped_column(String(16))  # [personal]
    reason: Mapped[str] = mapped_column(String(32))
    note: Mapped[str | None] = mapped_column(String(500))  # [personal] [health]
    urgency: Mapped[str] = mapped_column(String(16))  # normal, high
    status: Mapped[str] = mapped_column(String(16), default="open")
    created_at: Mapped[datetime] = _created_at()
