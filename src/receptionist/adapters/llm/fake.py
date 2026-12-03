"""A scripted LLM for deterministic tests: it returns the replies it was given, in order."""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from itertools import count
from typing import Any

from receptionist.agent.llm import LLMReply, Message, ToolCall, ToolSpec

_ids = count(1)


def text(reply: str) -> LLMReply:
    return LLMReply(text=reply)


def calls(name: str, **args: Any) -> LLMReply:
    return LLMReply(tool_calls=[ToolCall(id=f"call-{next(_ids)}", name=name, args=args)])


@dataclass(frozen=True)
class Request:
    system: str
    messages: list[Message]
    tools: list[str]
    require_tool: str | None


class FakeLLM:
    def __init__(self, script: Iterable[LLMReply]) -> None:
        self.script = list(script)
        self.requests: list[Request] = []

    async def complete(
        self,
        *,
        system: str,
        messages: Sequence[Message],
        tools: Sequence[ToolSpec],
        require_tool: str | None = None,
    ) -> LLMReply:
        self.requests.append(Request(system, list(messages), [t.name for t in tools], require_tool))
        if not self.script:
            raise AssertionError("FakeLLM: the script has no more replies")
        return self.script.pop(0)
