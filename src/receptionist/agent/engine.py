"""One conversation: takes caller text, returns the agent's reply.

Per caller turn:
1. detect the language (English or Dutch);
2. if the text has red-flag words, force a report_symptoms call (safety net);
3. call the LLM with the prompt for the current stage and only that stage's tools;
4. run the tool calls; a fixed reply from a tool ends the turn, otherwise the LLM gets the
   results and words the reply (at most MAX_ROUNDS model calls per turn);
5. check the LLM's own reply for invented numbers, and log the turn.
"""

import json
import logging
import time
from collections.abc import Callable
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from receptionist.agent import tools
from receptionist.agent.guard import unsupported_numbers
from receptionist.agent.llm import LLM, LLMUnavailable, Message
from receptionist.agent.prompts import system_prompt
from receptionist.agent.state import Stage, State
from receptionist.agent.templates import say
from receptionist.config import CLINIC_TZ
from receptionist.db.models import AppointmentType
from receptionist.domain.language import detect_language
from receptionist.domain.triage import has_red_flag
from receptionist.knowledge import Knowledge, Lang
from receptionist.services import conversations

log = logging.getLogger(__name__)
# Identify, search, then word the offer: three model calls; one spare.
MAX_ROUNDS = 4


def _clock() -> datetime:
    return datetime.now(CLINIC_TZ)


class Receptionist:
    def __init__(
        self,
        llm: LLM,
        db: async_sessionmaker[AsyncSession],
        knowledge: Knowledge,
        *,
        clock: Callable[[], datetime] = _clock,
        channel: str = "text",
        retention_days: int = 30,
        language: Lang = "nl",
    ) -> None:
        self.llm = llm
        self.db = db
        self.knowledge = knowledge
        self.clock = clock
        self.channel = channel
        self.retention_days = retention_days
        self.state = State(language=language)
        self.conversation_id: int | None = None
        self._types: dict[str, tuple[str, str]] = {}
        self._seq = 0

    @property
    def ended(self) -> bool:
        return self.state.stage is Stage.ENDED

    async def start(self) -> str:
        """Open the conversation log and return the greeting."""
        async with self.db.begin() as session:
            self.conversation_id = await conversations.start(
                session,
                channel=self.channel,
                language=self.state.language,
                now=self.clock(),
                retention_days=self.retention_days,
            )
            self._types = {
                t.code: (t.name_en, t.name_nl)
                for t in await session.scalars(
                    select(AppointmentType).order_by(AppointmentType.code)
                )
            }
        greeting = say("greeting", self.state.language, clinic=self.knowledge.clinic.name)
        self.state.history.append(Message(role="assistant", text=greeting))
        await self._log("agent", greeting)
        return greeting

    async def reply(self, caller_text: str) -> str:
        started = time.perf_counter()
        state = self.state
        state.language = detect_language(caller_text, state.language)
        state.history.append(Message(role="user", text=caller_text))
        await self._log("caller", caller_text)

        force = "report_symptoms" if has_red_flag(caller_text) else None
        text = await self._turn(force)
        state.history.append(Message(role="assistant", text=text))
        await self._log("agent", text, latency_ms=round((time.perf_counter() - started) * 1000))
        if self.ended:
            await self.finish()
        return text

    async def _turn(self, force: str | None) -> str:
        state = self.state
        for round_ in range(MAX_ROUNDS):
            now = self.clock()
            available = tools.available(state)
            system = system_prompt(state, self.knowledge, now, self._types)
            require = force if round_ == 0 and any(t.name == force for t in available) else None
            try:
                reply = await self.llm.complete(
                    system=system,
                    messages=state.history,
                    tools=tools.specs(available),
                    require_tool=require,
                )
            except LLMUnavailable:
                log.warning("LLM unavailable")
                return say("technical", state.language)

            if not reply.tool_calls:
                return self._checked(reply.text, system)

            state.history.append(
                Message(
                    role="assistant",
                    text=reply.text,
                    tool_calls=reply.tool_calls,
                    signature=reply.signature,
                )
            )
            fixed: list[str] = []
            ctx = tools.Context(state, self.db, self.knowledge, now, self.conversation_id)
            for call in reply.tool_calls:
                outcome = await tools.run(call, ctx)
                state.history.append(
                    Message(
                        role="tool",
                        tool_call_id=call.id,
                        tool_name=call.name,
                        result=outcome.result,
                    )
                )
                await self._log(
                    "tool", json.dumps(outcome.result, default=str), call.name, call.args
                )
                if outcome.say:
                    fixed.append(outcome.say)
            if fixed:
                return " ".join(fixed)
        return say("say_again", state.language)

    def _checked(self, text: str, system: str) -> str:
        """Replace an LLM reply that contains numbers from nowhere."""
        text = text.strip()
        if not text:
            return say("say_again", self.state.language)
        sources = system + "\n".join(
            m.text + json.dumps(m.result, default=str) for m in self.state.history
        )
        if unsupported_numbers(text, sources):
            log.warning("Replaced a reply with unsupported numbers")
            return say("unsure", self.state.language)
        return text

    async def finish(self) -> None:
        """Close the conversation log. Safe to call twice."""
        if self.conversation_id is None:
            return
        state = self.state
        kinds = [kind for kind, _ in state.done]
        outcome = (
            "escalated"
            if state.stage is Stage.ESCALATED or "callback" in kinds
            else ",".join(dict.fromkeys(kinds)) or ("ended" if self.ended else "abandoned")
        )
        async with self.db.begin() as session:
            await conversations.finish(
                session,
                self.conversation_id,
                now=self.clock(),
                outcome=outcome[:32],
                summary="; ".join(sentence for _, sentence in state.done),
                patient_id=state.patient.id if state.patient else None,
                language=state.language,
            )
        self.conversation_id = None

    async def _log(
        self,
        role: str,
        text: str,
        tool_name: str | None = None,
        tool_args: dict[str, object] | None = None,
        latency_ms: int | None = None,
    ) -> None:
        if self.conversation_id is None:
            return
        self._seq += 1
        async with self.db.begin() as session:
            await conversations.add_turn(
                session,
                self.conversation_id,
                seq=self._seq,
                role=role,
                text=text,
                stage=self.state.stage,
                tool_name=tool_name,
                tool_args=dict(tool_args) if tool_args is not None else None,
                latency_ms=latency_ms,
            )
