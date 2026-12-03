"""The LLM port: the only thing the agent knows about a language model.

Adapters (Gemini, a fake for tests, later a fallback wrapper) live in receptionist.adapters.llm.
"""

from collections.abc import Sequence
from typing import Any, Literal, Protocol

from pydantic import BaseModel, Field


class ToolSpec(BaseModel):
    name: str
    description: str
    parameters: dict[str, Any]  # JSON schema of the arguments


class ToolCall(BaseModel):
    id: str
    name: str
    args: dict[str, Any] = Field(default_factory=dict)
    # Opaque provider data that must be sent back with the call (Gemini "thought signatures").
    signature: bytes | None = None


class Message(BaseModel):
    role: Literal["user", "assistant", "tool"]
    text: str = ""
    tool_calls: list[ToolCall] = Field(default_factory=list)  # assistant only
    signature: bytes | None = None  # assistant text: provider data, see ToolCall
    # tool results only:
    tool_call_id: str | None = None
    tool_name: str | None = None
    result: dict[str, Any] | None = None


class LLMReply(BaseModel):
    text: str = ""
    tool_calls: list[ToolCall] = Field(default_factory=list)
    signature: bytes | None = None


class LLMUnavailable(Exception):
    """The model did not answer (timeout, overload). The agent falls back to a fixed reply."""


class LLM(Protocol):
    async def complete(
        self,
        *,
        system: str,
        messages: Sequence[Message],
        tools: Sequence[ToolSpec],
        require_tool: str | None = None,
    ) -> LLMReply:
        """One model call. `require_tool` forces a call to that tool (the red-flag safety net)."""
        ...
