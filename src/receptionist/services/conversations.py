"""The conversation log, and deleting it after the retention period (GDPR)."""

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from receptionist.db.models import Conversation, ConversationTurn
from receptionist.domain.privacy import mask_args
from receptionist.knowledge import Lang


async def start(
    session: AsyncSession, *, channel: str, language: Lang, now: datetime, retention_days: int
) -> int:
    conversation = Conversation(
        channel=channel,
        language=language,
        started_at=now,
        purge_after=now + timedelta(days=retention_days),
    )
    session.add(conversation)
    await session.flush()
    return conversation.id


async def add_turn(
    session: AsyncSession,
    conversation_id: int,
    *,
    seq: int,
    role: str,
    text: str,
    stage: str,
    tool_name: str | None = None,
    tool_args: dict[str, Any] | None = None,
    latency_ms: int | None = None,
) -> None:
    session.add(
        ConversationTurn(
            conversation_id=conversation_id,
            seq=seq,
            role=role,
            text=text,
            stage=stage,
            tool_name=tool_name,
            tool_args=mask_args(tool_args) if tool_args is not None else None,
            latency_ms=latency_ms,
        )
    )
    await session.flush()


async def finish(
    session: AsyncSession,
    conversation_id: int,
    *,
    now: datetime,
    outcome: str,
    summary: str,
    patient_id: int | None,
    language: Lang,
) -> None:
    conversation = await session.get(Conversation, conversation_id)
    if conversation is None:
        raise LookupError(f"conversation {conversation_id} not found")
    conversation.ended_at = now
    conversation.outcome = outcome
    conversation.summary = summary
    conversation.patient_id = patient_id
    conversation.language = language
    await session.flush()


async def purge_expired(session: AsyncSession, now: datetime) -> int:
    """Delete conversations (and, by cascade, their turns) past their retention date."""
    result = await session.execute(
        delete(Conversation).where(Conversation.purge_after <= now).returning(Conversation.id)
    )
    return len(result.all())
