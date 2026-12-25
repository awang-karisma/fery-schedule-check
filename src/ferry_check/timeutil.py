"""Indonesian date/time helpers."""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

ZONES = {
    "WIB": timezone(timedelta(hours=7), "WIB"),
    "WITA": timezone(timedelta(hours=8), "WITA"),
    "WIT": timezone(timedelta(hours=9), "WIT"),
}

MONTHS = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "mei": 5, "may": 5, "jun": 6, "jul": 7,
    "agu": 8, "ags": 8, "aug": 8, "sep": 9, "okt": 10, "oct": 10, "nov": 11, "des": 12, "dec": 12,
}

# Province -> zone, for Ferizy check-in times (local port time).
_WITA_PROVINCES = (
    "bali", "nusa tenggara", "sulawesi", "gorontalo",
    "kalimantan selatan", "kalimantan timur", "kalimantan utara",
)
_WIT_PROVINCES = ("maluku", "papua")

_DT_RE = re.compile(
    r"(?P<d>\d{1,2})\s+(?P<m>[A-Za-z]{3})[a-z]*\s+(?P<y>\d{4})\s+(?P<H>\d{1,2})[:.](?P<M>\d{2})\s*(?P<z>WITA|WIT|WIB)?"
)


def parse_id_datetime(text: str) -> datetime | None:
    """Parse ``25 Des 2026 10:00 WIB``."""
    m = _DT_RE.search(text or "")
    if not m:
        return None
    month = MONTHS.get(m.group("m").lower())
    if not month:
        return None
    tz = ZONES[m.group("z") or "WIB"]
    return datetime(int(m.group("y")), month, int(m.group("d")), int(m.group("H")), int(m.group("M")), tzinfo=tz)


def zone_for_province(province: str | None) -> timezone:
    p = (province or "").lower()
    if any(x in p for x in _WIT_PROVINCES):
        return ZONES["WIT"]
    if any(x in p for x in _WITA_PROVINCES):
        return ZONES["WITA"]
    return ZONES["WIB"]


_ID_MONTH_ABBR = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"]


def format_id(dt: datetime) -> str:
    return f"{dt.day:02d} {_ID_MONTH_ABBR[dt.month - 1]} {dt.year} {dt:%H:%M} {dt.tzname()}"


def iso(dt: datetime) -> str:
    """ISO 8601 with offset: the one format for every stored time."""
    return dt.isoformat(timespec="seconds")


def in_window(dt: datetime, now: datetime, window) -> bool:
    """Departure is still ahead and its local calendar date lies inside ``window``."""
    start, end = window
    return dt >= now and start <= dt.date() <= end
