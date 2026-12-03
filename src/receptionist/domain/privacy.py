"""Masking personal data before it is logged."""

from typing import Any

_NAME_KEYS = {"first_name", "last_name", "name"}
_FREE_TEXT_KEYS = {"note", "reason"}  # may contain health data


def mask_phone(phone: str) -> str:
    """'+32470112233' -> '+32*******33'."""
    digits = phone.strip()
    if len(digits) <= 5:
        return "*" * len(digits)
    return digits[:3] + "*" * (len(digits) - 5) + digits[-2:]


def mask_name(name: str) -> str:
    """'Jan Pieters' -> 'J. P.'."""
    return " ".join(f"{part[0].upper()}." for part in name.split() if part)


def mask_args(args: dict[str, Any]) -> dict[str, Any]:
    masked: dict[str, Any] = {}
    for key, value in args.items():
        if not isinstance(value, str):
            masked[key] = value
        elif key == "phone":
            masked[key] = mask_phone(value)
        elif key in _NAME_KEYS:
            masked[key] = mask_name(value)
        elif key == "date_of_birth":
            masked[key] = "****-**-**"
        elif key in _FREE_TEXT_KEYS:
            masked[key] = "[redacted]"
        else:
            masked[key] = value
    return masked
