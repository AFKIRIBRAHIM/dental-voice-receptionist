"""Phone numbers: only valid Belgian and Dutch numbers are accepted."""

from dataclasses import dataclass
from enum import StrEnum

import phonenumbers
from phonenumbers import NumberParseException, PhoneNumberFormat, PhoneNumberType

REGIONS = ("BE", "NL")  # tried in this order for numbers without a country code
_ACCEPTED_TYPES = {
    PhoneNumberType.MOBILE,
    PhoneNumberType.FIXED_LINE,
    PhoneNumberType.FIXED_LINE_OR_MOBILE,
    PhoneNumberType.VOIP,
}


class PhoneError(StrEnum):
    TOO_SHORT = "too_short"
    TOO_LONG = "too_long"
    FOREIGN = "foreign"  # valid, but not Belgian or Dutch
    INVALID = "invalid"


@dataclass(frozen=True)
class Phone:
    e164: str  # e.g. +32470112233
    region: str  # BE or NL

    @property
    def spoken(self) -> str:
        """National format, grouped for reading back: '0470 11 22 33'."""
        number = phonenumbers.parse(self.e164)
        return phonenumbers.format_number(number, PhoneNumberFormat.NATIONAL)


def parse_phone(text: str) -> Phone | PhoneError:
    cleaned = "".join(c for c in text if c.isdigit() or c == "+")
    if cleaned.startswith("00"):
        cleaned = "+" + cleaned[2:]
    first_error = PhoneError.INVALID
    for i, region in enumerate(REGIONS):
        try:
            number = phonenumbers.parse(cleaned, region)
        except NumberParseException:
            return PhoneError.INVALID
        if phonenumbers.is_valid_number(number):
            actual = phonenumbers.region_code_for_number(number)
            if actual not in REGIONS:
                return PhoneError.FOREIGN
            if phonenumbers.number_type(number) not in _ACCEPTED_TYPES:
                return PhoneError.INVALID
            e164 = phonenumbers.format_number(number, PhoneNumberFormat.E164)
            return Phone(e164=e164, region=actual)
        if i == 0:  # report the reason for the first region tried (Belgium)
            first_error = _reason(number, region)
    return first_error


# National numbers starting like this are mobile numbers (Belgium 04.., the Netherlands 06..).
_MOBILE_PREFIX = {"BE": "4", "NL": "6"}


def _reason(number: phonenumbers.PhoneNumber, region: str) -> PhoneError:
    if str(number.national_number).startswith(_MOBILE_PREFIX[region]):
        # "0479 1234" has the length of a fixed line, but is a mobile number that is too short.
        reason = phonenumbers.is_possible_number_for_type_with_reason(
            number, PhoneNumberType.MOBILE
        )
    else:
        reason = phonenumbers.is_possible_number_with_reason(number)
    if reason == phonenumbers.ValidationResult.TOO_SHORT:
        return PhoneError.TOO_SHORT
    if reason == phonenumbers.ValidationResult.TOO_LONG:
        return PhoneError.TOO_LONG
    return PhoneError.INVALID
