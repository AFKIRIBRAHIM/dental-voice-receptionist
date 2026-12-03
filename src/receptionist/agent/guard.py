"""A cheap check on the LLM's own words: numbers it says must come from somewhere.

In the spike the model invented an "emergency line". Every number in a reply (a price, a time, a
phone number) must appear in a tool result, the prompt or the caller's words; otherwise the reply
is replaced. Number words ("twenty") are not checked: stronger output checks come in Phase 5.
"""

import re

_DIGITS = re.compile(r"\d+")
ALWAYS_ALLOWED = {"112"}


def _runs(text: str) -> list[str]:
    return [run.lstrip("0") or "0" for run in _DIGITS.findall(text)]


def unsupported_numbers(reply: str, sources: str) -> list[str]:
    """Numbers in `reply` that do not occur in `sources` (digits compared without leading zeros)."""
    known = _runs(sources)
    missing = []
    for number in _runs(reply):
        if len(number) == 1 or number in ALWAYS_ALLOWED:
            continue
        if not any(number in run for run in known):
            missing.append(number)
    return missing
