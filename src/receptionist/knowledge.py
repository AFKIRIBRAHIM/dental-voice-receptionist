"""The clinic knowledge file (knowledge/clinic.yaml), checked when it is loaded."""

from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict

Lang = Literal["en", "nl"]


class _Model(BaseModel):
    # Unknown keys are errors: a typo must not silently drop a fact.
    model_config = ConfigDict(extra="forbid", frozen=True)


class Text(_Model):
    """A text in both languages. Both are required."""

    en: str
    nl: str

    def get(self, lang: Lang) -> str:
        return self.en if lang == "en" else self.nl


class Address(_Model):
    street: str
    postal_code: str
    city: str
    country: Text


class Clinic(_Model):
    name: str
    address: Address


class Price(_Model):
    code: str
    eur: int
    label: Text
    note: Text | None = None


class Insurance(_Model):
    belgium: Text
    netherlands: Text
    third_party_payment: Text


class Cancellation(_Model):
    notice_hours: int
    late_fee_eur: int
    text: Text


class Policies(_Model):
    cancellation: Cancellation
    new_patients: Text
    children: Text
    payment: Text
    accessibility_parking: Text


class LifeThreatening(_Model):
    number: str
    text: Text  # general advice: "if you have ..., call 112"
    call_now: Text  # when the caller has such a sign


class OutOfHours(_Model):
    phone: str
    text: Text


class Emergency(_Model):
    life_threatening: LifeThreatening
    during_hours: Text
    out_of_hours: OutOfHours


class Knowledge(_Model):
    clinic: Clinic
    services: Text
    prices: list[Price]
    insurance: Insurance
    policies: Policies
    emergency: Emergency


def load_knowledge(path: Path) -> Knowledge:
    with path.open(encoding="utf-8") as f:
        return Knowledge.model_validate(yaml.safe_load(f))
