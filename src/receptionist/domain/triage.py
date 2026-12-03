"""Dental triage: code, not the LLM, decides how urgent symptoms are.

The LLM only reports which symptoms the caller mentioned. Clinical review of these lists is
needed before real use.
"""

import re
from collections.abc import Iterable
from enum import StrEnum


class Symptom(StrEnum):
    BREATHING_DIFFICULTY = "breathing_difficulty"
    SWALLOWING_DIFFICULTY = "swallowing_difficulty"
    SWELLING_SPREADING = "swelling_spreading"  # towards eye, neck or throat
    UNCONTROLLED_BLEEDING = "uncontrolled_bleeding"
    HEAD_INJURY = "head_injury"
    FEVER_WITH_SWELLING = "fever_with_swelling"
    SEVERE_PAIN = "severe_pain"
    BROKEN_TOOTH = "broken_tooth"
    KNOCKED_OUT_TOOTH = "knocked_out_tooth"
    LOST_FILLING = "lost_filling"
    SWELLING = "swelling"
    BLEEDING_AFTER_EXTRACTION = "bleeding_after_extraction"
    MILD_PAIN = "mild_pain"
    OTHER = "other"


class Urgency(StrEnum):
    LIFE_THREATENING = "life_threatening"
    URGENT = "urgent"
    ROUTINE = "routine"


LIFE_THREATENING = {
    Symptom.BREATHING_DIFFICULTY,
    Symptom.SWALLOWING_DIFFICULTY,
    Symptom.SWELLING_SPREADING,
    Symptom.UNCONTROLLED_BLEEDING,
    Symptom.HEAD_INJURY,
    Symptom.FEVER_WITH_SWELLING,
}
URGENT = {
    Symptom.SEVERE_PAIN,
    Symptom.BROKEN_TOOTH,
    Symptom.KNOCKED_OUT_TOOTH,
    Symptom.LOST_FILLING,
    Symptom.SWELLING,
    Symptom.BLEEDING_AFTER_EXTRACTION,
}


def triage(symptoms: Iterable[Symptom]) -> Urgency:
    found = set(symptoms)
    if found & LIFE_THREATENING:
        return Urgency.LIFE_THREATENING
    if found & URGENT:
        return Urgency.URGENT
    return Urgency.ROUTINE


# Safety net: these words force a triage step in the same turn, even if the LLM would miss them.
# They do not decide the outcome (a caller may say "no trouble breathing"); triage() does.
_RED_FLAGS = re.compile(
    r"breath|swallow|chok|suffocat|bleed\w* (?:a lot|heavily|won't stop|doesn't stop)"
    # swelling within a few words of eye, neck or throat
    r"|swell\w*(?: [\w']+){0,4} (?:eye|neck|throat)|unconscious|passed out"
    r"|adem|slik|stik|bloed\w* (?:veel|hevig|stopt niet|blijft)"
    r"|zwel\w*(?: \w+){0,4} (?:oog|hals|nek|keel)"
    r"|bewusteloos|flauwgevallen",
    re.IGNORECASE,
)


def has_red_flag(text: str) -> bool:
    return _RED_FLAGS.search(text) is not None
