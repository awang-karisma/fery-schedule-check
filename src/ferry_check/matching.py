"""Normalisation of ticket class names across providers.

ALP names vehicle classes like ``Gol IV A: Sedan, Jeep dan sejenisnya``; Ferizy Trip uses
``Golongan IV - Penumpang`` with service code ``GOL IV A``; ferizy.com uses ``GOLONGAN IVA``.
Users may write ``IV A``, ``4A``, ``Gol IV Penumpang`` and so on. All of these reduce to
``("IV", "A")``.
"""

from __future__ import annotations

import re

_ROMAN = {"I": 1, "V": 5, "X": 10}
_TO_ROMAN = {1: "I", 2: "II", 3: "III", 4: "IV", 5: "V", 6: "VI", 7: "VII", 8: "VIII", 9: "IX"}
_SUFFIX = {"a": "A", "b": "B", "penumpang": "A", "barang": "B"}

_VEHICLE_RE = re.compile(
    r"^\s*(?:gol(?:ongan)?\.?\s*)?"
    r"(?:(?P<joined>[ivx]+)(?P<jsuf>[ab])(?![a-z])"  # GOLONGAN IVA, VIB
    r"|(?P<num>[ivx]+(?![a-z])|\d(?!\d))\s*-?\s*(?P<suf>a|b|penumpang|barang)?\b)",
    re.IGNORECASE,
)


def _roman_value(s: str) -> int:
    total, prev = 0, 0
    for ch in reversed(s.upper()):
        v = _ROMAN[ch]
        total = total - v if v < prev else total + v
        prev = max(prev, v)
    return total


def vehicle_key(text: str) -> tuple[str, str] | None:
    """Return ``(roman, suffix)`` for a vehicle class string, or None if it is not one."""
    if not text:
        return None
    m = _VEHICLE_RE.search(text.strip())
    if not m:
        return None
    num = m.group("joined") or m.group("num")
    value = int(num) if num.isdigit() else _roman_value(num)
    if value not in _TO_ROMAN:
        return None
    suffix = _SUFFIX.get((m.group("jsuf") or m.group("suf") or "").lower(), "")
    return _TO_ROMAN[value], suffix


# Valid VEHICLE_CLASS values: official Indonesian ferry vehicle classes ("golongan").
# A = passenger vehicle, B = goods vehicle (only IV, V and VI are split).
VEHICLE_CLASSES: dict[str, str] = {
    "I": "Bicycle",
    "II": "Motorcycle under 500 cc",
    "III": "Motorcycle 500 cc or more, three-wheeler",
    "IVA": "Car, jeep, MPV up to 5 m (passenger)",
    "IVB": "Pickup or small box truck up to 5 m (goods)",
    "VA": "Minibus 5–7 m (passenger)",
    "VB": "Truck 5–7 m (goods)",
    "VIA": "Bus 7–10 m (passenger)",
    "VIB": "Truck 7–10 m (goods)",
    "VII": "Tractor-trailer / tanker 10–12 m",
    "VIII": "Tractor-trailer / tanker 12–16 m",
    "IX": "Tractor-trailer over 16 m, heavy equipment",
}
_CODE_RE = re.compile(r"^(?:GOL(?:ONGAN)?\.?)?\s*(IX|VIII|VII|VI|V|IV|III|II|I)\s*-?\s*(A|B)?$")


def parse_vehicle_class(value: str) -> str:
    """Normalise a VEHICLE_CLASS setting to its code (``"iv a"`` → ``"IVA"``); "" stays ""."""
    raw = (value or "").strip()
    if not raw:
        return ""
    m = _CODE_RE.match(raw.upper())
    code = (m.group(1) + (m.group(2) or "")) if m else ""
    if code not in VEHICLE_CLASSES:
        raise ValueError(
            f"Invalid VEHICLE_CLASS {value!r}. Use one of: {', '.join(VEHICLE_CLASSES)} (empty for foot passengers)"
        )
    return code


def _code_key(code: str) -> tuple[str, str]:
    return (code[:-1], code[-1]) if code[-1] in "AB" else (code, "")


def is_vehicle_name(name: str) -> bool:
    return bool(re.match(r"^\s*gol(?:ongan)?\b", name, re.IGNORECASE))


def vehicle_matches(wanted: str, candidate: str) -> bool:
    """True if the provider class ``candidate`` (e.g. "Gol IV A: Sedan…") is the code ``wanted`` ("IVA")."""
    c = vehicle_key(candidate)
    if not wanted or not c or not is_vehicle_name(candidate):
        return False
    return _code_key(parse_vehicle_class(wanted)) == c


PASSENGER_KINDS = {
    "adult": ("dewasa",),
    "child": ("anak",),
    "infant": ("bayi",),
}


def passenger_kind(name: str) -> str | None:
    low = name.lower()
    if is_vehicle_name(name):
        return None
    for kind, words in PASSENGER_KINDS.items():
        if any(w in low for w in words):
            return kind
    return None


def passenger_matches(kind: str, name: str, passenger_class: str = "") -> bool:
    if passenger_kind(name) != kind:
        return False
    return not passenger_class or passenger_class.lower() in name.lower()
