import pytest

from receptionist.domain.phone import Phone, PhoneError, parse_phone


@pytest.mark.parametrize(
    ("text", "e164", "spoken"),
    [
        ("0470 11 22 33", "+32470112233", "0470 11 22 33"),
        ("+32 470 11 22 33", "+32470112233", "0470 11 22 33"),
        ("0032470112233", "+32470112233", "0470 11 22 33"),
        ("0470/11.22.33", "+32470112233", "0470 11 22 33"),
        ("015 21 23 45", "+3215212345", "015 21 23 45"),
        ("06 12345678", "+31612345678", "06 12345678"),
        ("+31 20 123 4567", "+31201234567", "020 123 4567"),
    ],
)
def test_valid_belgian_and_dutch_numbers(text: str, e164: str, spoken: str) -> None:
    phone = parse_phone(text)
    assert isinstance(phone, Phone)
    assert (phone.e164, phone.spoken) == (e164, spoken)


@pytest.mark.parametrize(
    ("text", "error"),
    [
        ("0479 1234", PhoneError.TOO_SHORT),  # a mobile number missing digits, as in the spike
        ("0470 11 22 33 44", PhoneError.TOO_LONG),
        ("+44 20 7946 0958", PhoneError.FOREIGN),
        ("hello", PhoneError.INVALID),
        ("", PhoneError.INVALID),
    ],
)
def test_rejected_numbers(text: str, error: PhoneError) -> None:
    assert parse_phone(text) == error


def test_short_dutch_mobile_can_be_a_valid_belgian_number() -> None:
    """Known limit: '06 1234567' is a Belgian landline (061). The read-back must catch this."""
    phone = parse_phone("06 1234567")
    assert isinstance(phone, Phone)
    assert phone.region == "BE"
    assert phone.spoken == "061 23 45 67"
