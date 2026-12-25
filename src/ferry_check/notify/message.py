"""Turn a diff into a short push notification."""

from __future__ import annotations

from ferry_check.diff import Diff
from ferry_check.models import Schedule

MAX_MESSAGE = 1024  # Pushover limit
_SHORT = {"alp": "ALP", "ferizy": "Ferizy"}


def _line(prefix: str, s: Schedule, extra: str = "") -> str:
    mark = "✅" if s.match_available else "❌"
    ship = f" {s.ship}" if s.ship else ""
    return f"{prefix} {mark} {_SHORT.get(s.provider, s.provider)} {s.departure_text}{ship}{extra}"


def format_message(diff: Diff, route: str) -> tuple[str, str]:
    """Return ``(title, message)``."""
    bookable_new = [s for s in diff.added if s.match_available]
    opened = [c for c in diff.changed if c.schedule.match_available]
    if bookable_new or opened:
        title = f"🎫 Tickets available: {route}"
    else:
        title = f"⛴️ Schedule changed: {route}"
    lines: list[str] = []
    for s in diff.added:
        lines.append(_line("➕", s))
    for c in diff.changed:
        lines.append(_line("✏️", c.schedule, ": " + "; ".join(c.details)))
    for s in diff.removed:
        lines.append(f"➖ {_SHORT.get(s.provider, s.provider)} {s.departure_text}" + (f" {s.ship}" if s.ship else ""))
    message = ""
    for i, line in enumerate(lines):
        rest = len(lines) - i
        candidate = (message + "\n" + line) if message else line
        if len(candidate) > MAX_MESSAGE - 30:
            message += f"\n… and {rest} more"
            break
        message = candidate
    return title[:250], message or "Schedule changed"
