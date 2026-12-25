"""Normalisation of ticket class names across providers.

ALP names vehicle classes like ``Gol IV A: Sedan, Jeep dan sejenisnya``; Ferizy uses
``Golongan IV - Penumpang`` with service code ``GOL IV A``. Users may write ``IV A``,
``4A``, ``Gol IV Penumpang`` and so on. All of these reduce to ``("IV", "A")``.
"""

from __future__ import annotations

import re

_ROMAN = {"I": 1, "V": 5, "X": 10}
_TO_ROMAN = {1: "I", 2: "II", 3: "III", 4: "IV", 5: "V", 6: "VI", 7: "VII", 8: "VIII", 9: "IX"}
_SUFFIX = {"a": "A", "b": "B", "penumpang": "A", "barang": "B"}

_VEHICLE_RE = re.compile(
    r"^\s*(?:gol(?:ongan)?\.?\s*)?(?P<num>[ivx]+(?![a-z])|\d(?!\d))\s*-?\s*(?P<suf>a|b|penumpang|barang)?\b",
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
    num = m.group("num")
    value = int(num) if num.isdigit() else _roman_value(num)
    if value not in _TO_ROMAN:
        return None
    suffix = _SUFFIX.get((m.group("suf") or "").lower(), "")
    return _TO_ROMAN[value], suffix


def is_vehicle_name(name: str) -> bool:
    return bool(re.match(r"^\s*gol(?:ongan)?\b", name, re.IGNORECASE))


def vehicle_matches(wanted: str, candidate: str) -> bool:
    """True if the provider class ``candidate`` is the vehicle class the user ``wanted``."""
    w, c = vehicle_key(wanted), vehicle_key(candidate)
    if not w or not c or not is_vehicle_name(candidate):
        return False
    if w[0] != c[0]:
        return False
    # "IV" without A/B matches both IV A and IV B; "IV A" only matches IV A.
    return not w[1] or w[1] == c[1]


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
