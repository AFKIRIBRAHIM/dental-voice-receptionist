"""Names: spelled input, spelling out for read-back, and loose matching."""

import re
import unicodedata
from difflib import SequenceMatcher

from receptionist.knowledge import Lang

_ALLOWED = re.compile(r"^[^\W\d_]+(?:[ '\-][^\W\d_]+)*$")  # letters, with spaces ' or -
# Loose enough for small speech-to-text errors ("Peters" for "Pieters", "van Damme" for
# "Vandamme"), while phone number and date of birth must match exactly.
MATCH_THRESHOLD = 0.8


def parse_name(text: str) -> str | None:
    """Accept 'Pieters', 'de Vries', or spelled letters 'P-I-E-T-E-R-S' / 'p i e t e r s'.

    Returns the cleaned name, or None if it is not a plausible name.
    """
    text = " ".join(text.split()).strip(" .,")
    tokens = [t for t in re.split(r"[\s,.\-]+", text) if t]
    if len(tokens) >= 2 and all(len(t) == 1 for t in tokens):
        text = "".join(tokens)
    if not text or len(text) > 100 or not _ALLOWED.match(text):
        return None
    # Respect the caller's capitals ("de Vries"); only fix all-lowercase or all-uppercase input.
    if text.islower() or text.isupper():
        text = " ".join(part.capitalize() for part in text.lower().split(" "))
    return text


def spell_out(name: str, lang: Lang) -> str:
    """'de Vries' -> 'D, E, space, V, R, I, E, S'."""
    space = "space" if lang == "en" else "spatie"
    hyphen = "hyphen" if lang == "en" else "koppelteken"
    words = {" ": space, "-": hyphen, "'": "apostrophe" if lang == "en" else "apostrof"}
    return ", ".join(words.get(c, c.upper()) for c in name)


def _normalise(name: str) -> str:
    decomposed = unicodedata.normalize("NFKD", name.casefold())
    return "".join(c for c in decomposed if c.isalpha())


def names_match(given: str, stored: str) -> bool:
    a, b = _normalise(given), _normalise(stored)
    if not a or not b:
        return False
    return a == b or SequenceMatcher(None, a, b).ratio() >= MATCH_THRESHOLD
