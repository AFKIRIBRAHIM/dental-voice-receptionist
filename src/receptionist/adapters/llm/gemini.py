"""Google Gemini behind the LLM port."""

import asyncio
import logging
from collections.abc import Sequence
from typing import Any

from google import genai
from google.genai import errors
from google.genai import types as gt

from receptionist.agent.llm import LLMReply, LLMUnavailable, Message, ToolCall, ToolSpec

log = logging.getLogger(__name__)
RETRY_STATUS = {429, 500, 503, 504}
RETRY_DELAY_S = 0.5


class GeminiLLM:
    def __init__(
        self, *, api_key: str, model: str, thinking_level: str, timeout_s: float, retries: int = 1
    ) -> None:
        self._client = genai.Client(
            api_key=api_key, http_options=gt.HttpOptions(timeout=int(timeout_s * 1000))
        )
        self._model = model
        self._thinking = gt.ThinkingLevel(thinking_level.upper())
        self._retries = retries

    async def aclose(self) -> None:
        await self._client.aio.aclose()

    async def complete(
        self,
        *,
        system: str,
        messages: Sequence[Message],
        tools: Sequence[ToolSpec],
        require_tool: str | None = None,
    ) -> LLMReply:
        config = gt.GenerateContentConfig(
            system_instruction=system,
            tools=[
                gt.Tool(
                    function_declarations=[
                        gt.FunctionDeclaration(
                            name=t.name,
                            description=t.description,
                            parameters_json_schema=t.parameters,
                        )
                        for t in tools
                    ]
                )
            ]
            if tools
            else None,
            tool_config=gt.ToolConfig(
                function_calling_config=gt.FunctionCallingConfig(
                    mode=gt.FunctionCallingConfigMode.ANY,
                    allowed_function_names=[require_tool],
                )
            )
            if require_tool
            else None,
            thinking_config=gt.ThinkingConfig(thinking_level=self._thinking),
            automatic_function_calling=gt.AutomaticFunctionCallingConfig(disable=True),
        )
        contents = _contents(messages)
        for attempt in range(self._retries + 1):
            try:
                response = await self._client.aio.models.generate_content(
                    model=self._model, contents=contents, config=config
                )
                return _reply(response)
            except errors.APIError as e:
                if e.code not in RETRY_STATUS or attempt == self._retries:
                    log.warning("Gemini error %s", e.code)
                    raise LLMUnavailable(str(e.code)) from e
                # Short backoff: every second of waiting is silence for a caller.
                await asyncio.sleep(RETRY_DELAY_S * 2**attempt)
            except Exception as e:
                # Timeouts and connection errors come from httpx or httpx2, whichever the SDK
                # found installed. Any failure here means: no answer, use the fixed reply.
                log.warning("Gemini call failed: %s", type(e).__name__)
                raise LLMUnavailable(type(e).__name__) from e
        raise LLMUnavailable("no answer")  # unreachable


def _contents(messages: Sequence[Message]) -> list[gt.Content]:
    """Our messages to Gemini contents. Consecutive tool results become one 'user' turn."""
    contents: list[gt.Content] = []
    for m in messages:
        if m.role == "user":
            contents.append(gt.Content(role="user", parts=[gt.Part(text=m.text)]))
        elif m.role == "assistant":
            parts: list[gt.Part] = []
            if m.text:
                parts.append(gt.Part(text=m.text, thought_signature=m.signature))
            parts.extend(
                gt.Part(
                    function_call=gt.FunctionCall(id=c.id, name=c.name, args=c.args),
                    thought_signature=c.signature,
                )
                for c in m.tool_calls
            )
            contents.append(gt.Content(role="model", parts=parts))
        else:
            part = gt.Part(
                function_response=gt.FunctionResponse(
                    id=m.tool_call_id, name=m.tool_name, response=m.result or {}
                )
            )
            last = contents[-1] if contents else None
            if (
                last is not None
                and last.role == "user"
                and last.parts
                and last.parts[0].function_response
            ):
                last.parts.append(part)
            else:
                contents.append(gt.Content(role="user", parts=[part]))
    return contents


def _reply(response: gt.GenerateContentResponse) -> LLMReply:
    candidate = response.candidates[0] if response.candidates else None
    parts = candidate.content.parts if candidate and candidate.content else None
    texts: list[str] = []
    calls: list[ToolCall] = []
    signature: bytes | None = None
    for i, part in enumerate(parts or []):
        if part.thought:
            continue
        if part.function_call:
            fc = part.function_call
            args: dict[str, Any] = dict(fc.args or {})
            calls.append(
                ToolCall(
                    id=fc.id or f"call-{i}",
                    name=fc.name or "",
                    args=args,
                    signature=part.thought_signature,
                )
            )
        elif part.text:
            texts.append(part.text)
            signature = signature or part.thought_signature
    return LLMReply(text="".join(texts), tool_calls=calls, signature=signature)
