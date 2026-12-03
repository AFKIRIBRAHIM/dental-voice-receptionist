"""Escalations: a colleague must call the caller back."""

from enum import StrEnum

from sqlalchemy.ext.asyncio import AsyncSession

from receptionist.db.models import CallbackRequest


class Urgency(StrEnum):
    NORMAL = "normal"
    HIGH = "high"


async def request_callback(
    session: AsyncSession,
    *,
    phone_e164: str,
    reason: str,
    urgency: Urgency,
    name: str | None = None,
    note: str | None = None,
    patient_id: int | None = None,
    conversation_id: int | None = None,
) -> int:
    request = CallbackRequest(
        conversation_id=conversation_id,
        patient_id=patient_id,
        name=name,
        phone_e164=phone_e164,
        reason=reason,
        note=note[:500] if note else None,
        urgency=urgency,
    )
    session.add(request)
    await session.flush()
    return request.id
