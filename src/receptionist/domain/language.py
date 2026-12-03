"""English or Dutch? A small word-count heuristic: good enough for two clearly different languages.

In voice mode the speech-to-text language will be used instead.
"""

import re

from receptionist.knowledge import Lang


def _words(text: str) -> frozenset[str]:
    return frozenset(text.split())


_EN = _words(
    """i the a an and not want would like my you your of for on with that can but yes no thanks
    thank please appointment dentist tomorrow when how what where are have am to it me this do
    does need could hello hi good morning afternoon okay sure bye goodbye"""
)
_NL = _words(
    """ik de het een en niet wil graag mijn u je jij van voor op met dat kan maar ja nee dank
    bedankt alstublieft afspraak tandarts morgen wanneer hoe wat waar zijn heb ben uw om naar er
    is dit doe moet zou kunt goedemiddag goedemorgen goedendag dag hallo oké tot ziens"""
)
_WORD = re.compile(r"[^\W\d_]+")


def detect_language(text: str, previous: Lang) -> Lang:
    """The language with more known words; on a tie (e.g. 'OK', a number) keep the previous one."""
    words = [w.casefold() for w in _WORD.findall(text)]
    en = sum(w in _EN for w in words)
    nl = sum(w in _NL for w in words)
    if en > nl:
        return "en"
    if nl > en:
        return "nl"
    return previous
