from datetime import datetime
from pathlib import Path
from string import Formatter

import pytest

from receptionist.agent.guard import unsupported_numbers
from receptionist.agent.prompts import system_prompt
from receptionist.agent.state import Intent, Stage, State
from receptionist.agent.templates import TEMPLATES, join_list
from receptionist.config import CLINIC_TZ
from receptionist.knowledge import load_knowledge


def _fields(text: str) -> set[str]:
    return {name for _, name, _, _ in Formatter().parse(text) if name}


@pytest.mark.parametrize("key", sorted(TEMPLATES))
def test_every_template_has_both_languages_with_the_same_fields(key: str) -> None:
    template = TEMPLATES[key]
    assert set(template) == {"en", "nl"}
    assert _fields(template["en"]) == _fields(template["nl"])


@pytest.mark.parametrize("key", sorted(TEMPLATES))
def test_templates_stay_short(key: str) -> None:
    for text in TEMPLATES[key].values():
        assert len(text) <= 160, "a spoken reply should be one or two short sentences"


def test_join_list() -> None:
    assert join_list(["a"], "en") == "a"
    assert join_list(["a", "b", "c"], "nl") == "a, b en c"


@pytest.mark.parametrize(
    ("reply", "sources", "missing"),
    [
        ("Call our emergency line on 0800 12 345.", "nothing", ["800", "12", "345"]),
        ("A check-up costs 30 euros.", '{"eur": 30}', []),
        ("I have Monday 7 December at 13:30.", "2026-12-07T13:30:00+01:00 Monday 7 December", []),
        ("Your number is 0470 11 22 33.", "+32470112233", []),
        ("Please call 112 right away.", "", []),
        ("I have 3 options.", "", []),  # single digits are not checked
    ],
)
def test_unsupported_numbers(reply: str, sources: str, missing: list[str]) -> None:
    assert unsupported_numbers(reply, sources) == missing


def test_prompt_follows_the_state(knowledge_file: Path) -> None:
    knowledge = load_knowledge(knowledge_file)
    now = datetime(2026, 12, 7, 9, 0, tzinfo=CLINIC_TZ)
    types = {"checkup": ("check-up", "controle")}
    state = State(language="nl", stage=Stage.IDENTIFY, intent=Intent.BOOK)
    prompt = system_prompt(state, knowledge, now, types)
    assert "Reply in Dutch" in prompt
    assert "Monday 7 December at 09:00, 2026-12-07" in prompt
    assert "register_patient" in prompt  # new patients only when booking
    state.intent = Intent.CANCEL
    assert "register_patient" not in system_prompt(state, knowledge, now, types)
