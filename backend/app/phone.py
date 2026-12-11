"""Pakistani mobile number normalisation.

Accepted inputs (spaces, dashes, dots and brackets ignored):
  03001234567, 3001234567, 923001234567, +923001234567, 00923001234567
Canonical form: 923001234567 (12 digits). We deliberately do not infer network ownership
from the prefix: mobile number portability means a 030x prefix is not proof of a Jazz SIM.
"""
import re

_STRIP = re.compile(r"[\s\-().]")
_CANONICAL = re.compile(r"^923\d{9}$")


def normalize_phone(raw: str | None) -> str | None:
    if not raw:
        return None
    s = _STRIP.sub("", str(raw).strip())
    if s.startswith("+"):
        s = s[1:]
    if not s.isdigit():
        return None
    if s.startswith("0092"):
        s = s[2:]
    elif s.startswith("03") and len(s) == 11:
        s = "92" + s[1:]
    elif s.startswith("3") and len(s) == 10:
        s = "92" + s
    return s if _CANONICAL.match(s) else None


def display_phone(canonical: str) -> str:
    """923001234567 -> 0300-1234567"""
    if not canonical or len(canonical) != 12:
        return canonical or ""
    local = "0" + canonical[2:]
    return f"{local[:4]}-{local[4:]}"


def mask_phone(canonical: str) -> str:
    """923001234567 -> 0300-***4567"""
    if not canonical or len(canonical) != 12:
        return "***"
    local = "0" + canonical[2:]
    return f"{local[:4]}-***{local[-4:]}"
