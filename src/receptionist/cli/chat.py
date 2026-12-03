"""Terminal chat with the receptionist (text mode, real database, real LLM).

Run: uv run receptionist-chat [--debug] [--lang en]
Type your messages; an empty line or Ctrl+C ends the chat.
"""

import argparse
import asyncio
import json
import logging

from receptionist.adapters.llm.gemini import GeminiLLM
from receptionist.agent.engine import Receptionist
from receptionist.aio import run
from receptionist.config import Settings
from receptionist.db.session import database_url, make_engine, make_session_factory
from receptionist.domain.privacy import mask_args
from receptionist.knowledge import load_knowledge


def _show_debug(agent: Receptionist, start: int) -> None:
    """Tool calls of the last turn, with personal data masked."""
    for message in agent.state.history[start:]:
        for call in message.tool_calls:
            print(f"    [tool] {call.name} {json.dumps(mask_args(call.args), ensure_ascii=False)}")
        if message.role == "tool" and message.result and "error" in message.result:
            print(f"    [error] {message.result['error']}")
    print(f"    [stage] {agent.state.stage}  [language] {agent.state.language}")


async def _chat(debug: bool, lang: str) -> None:
    settings = Settings()
    if settings.google_api_key is None:
        raise SystemExit("GOOGLE_API_KEY is missing in .env")
    llm = GeminiLLM(
        api_key=settings.google_api_key.get_secret_value(),
        model=settings.llm_model,
        thinking_level=settings.llm_thinking_level,
        timeout_s=settings.llm_timeout_s,
    )
    engine = make_engine(database_url(settings))
    agent = Receptionist(
        llm,
        make_session_factory(engine),
        load_knowledge(settings.knowledge_file),
        retention_days=settings.conversation_retention_days,
        language="en" if lang == "en" else "nl",
    )
    try:
        print(f"agent > {await agent.start()}")
        while not agent.ended:
            try:
                line = (await asyncio.to_thread(input, "you   > ")).strip()
            except EOFError:
                break
            if not line:
                break
            start = len(agent.state.history)
            print(f"agent > {await agent.reply(line)}")
            if debug:
                _show_debug(agent, start)
    finally:
        await agent.finish()
        await llm.aclose()
        await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description="Chat with the receptionist in the terminal.")
    parser.add_argument("--debug", action="store_true", help="show tool calls and stages")
    parser.add_argument("--lang", choices=["nl", "en"], default="nl", help="greeting language")
    args = parser.parse_args()
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    try:
        run(_chat(args.debug, args.lang))
    except KeyboardInterrupt:
        print()
