from pathlib import Path

import phonenumbers
import pytest
from pydantic import ValidationError

from receptionist.db.seed import APPOINTMENT_TYPES, PATIENTS
from receptionist.knowledge import load_knowledge


def test_clinic_file_loads(knowledge_file: Path) -> None:
    knowledge = load_knowledge(knowledge_file)
    assert knowledge.emergency.life_threatening.number == "112"


def test_every_price_belongs_to_an_appointment_type(knowledge_file: Path) -> None:
    prices = {p.code for p in load_knowledge(knowledge_file).prices}
    assert prices == {code for code, *_ in APPOINTMENT_TYPES}


def test_missing_translation_is_rejected(tmp_path: Path, knowledge_file: Path) -> None:
    broken = knowledge_file.read_text(encoding="utf-8").replace(
        "    nl: Annuleer minstens", "    xx: Annuleer minstens"
    )
    path = tmp_path / "clinic.yaml"
    path.write_text(broken, encoding="utf-8")
    with pytest.raises(ValidationError):
        load_knowledge(path)


@pytest.mark.parametrize("phone", [p for _, _, p, _, _ in PATIENTS])
def test_seed_phone_numbers_are_valid(phone: str) -> None:
    assert phonenumbers.is_valid_number(phonenumbers.parse(phone))
