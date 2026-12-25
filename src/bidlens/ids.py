"""Format rules for Indian business IDs. Plain code, no AI."""

import re

_CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
_PAN = re.compile(r"[A-Z]{5}\d{4}[A-Z]")
_GSTIN = re.compile(r"\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]")
_UDYAM = re.compile(r"UDYAM-[A-Z]{2}-\d{2}-\d{7}")


def is_pan(value: str) -> bool:
    return _PAN.fullmatch(value) is not None


def is_udyam(value: str) -> bool:
    return _UDYAM.fullmatch(value) is not None


def is_gstin_shape(value: str) -> bool:
    """Right pattern only. The check digit is a separate question."""
    return _GSTIN.fullmatch(value) is not None


def gstin_check_digit(first_14: str) -> str:
    """Weights go 1, 2, 1, 2...; each product adds its base-36 'tens' and 'units'."""
    total = 0
    for i, char in enumerate(first_14):
        product = _CHARS.index(char) * (1 if i % 2 == 0 else 2)
        total += product // 36 + product % 36
    return _CHARS[(36 - total % 36) % 36]


def pan_in_gstin(gstin: str) -> str:
    """Characters 3 to 12 of a GSTIN are the holder's PAN."""
    return gstin[2:12]
