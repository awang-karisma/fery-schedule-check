"""Compare stored schedules with freshly fetched ones.

Only meaningful differences count, so notifications fire when the schedule really changed:

- a departure appears or disappears (departures that are simply in the past now, or
  dropped out of the rolling window, are not "removed");
- the availability of a relevant ticket class flips, its status text changes (when the
  provider has no quota number), or its price changes;
- the overall "your party can book this" flag flips.

Raw quota numbers (Ferizy) change constantly and are deliberately not compared; only
whether the quota covers the party is. With ``quota_below`` (``NOTIFY_QUOTA_BELOW``) set,
a class whose quota drops from at least that number to below it also counts, once per
crossing: it counts again only after the quota has gone back up to the number or above.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime

from ferry_check.models import Schedule, TicketClass
from ferry_check.timeutil import in_window


@dataclass
class Change:
    schedule: Schedule
    details: list[str] = field(default_factory=list)


@dataclass
class Diff:
    added: list[Schedule] = field(default_factory=list)
    removed: list[Schedule] = field(default_factory=list)
    changed: list[Change] = field(default_factory=list)

    @property
    def empty(self) -> bool:
        return not (self.added or self.removed or self.changed)

    def by_trip(self, default: str | None = None) -> dict[str | None, "Diff"]:
        """Split per trip id (schedules from old data without one go to ``default``)."""
        parts: dict[str | None, Diff] = {}
        for s in self.added:
            parts.setdefault(s.trip or default, Diff()).added.append(s)
        for s in self.removed:
            parts.setdefault(s.trip or default, Diff()).removed.append(s)
        for c in self.changed:
            parts.setdefault(c.schedule.trip or default, Diff()).changed.append(c)
        return parts


def _relevant(classes: list[TicketClass]) -> list[TicketClass]:
    matching = [c for c in classes if c.matches]
    return matching or classes


def _same_state(a: TicketClass, b: TicketClass) -> bool:
    """Availability and price match; the status text counts only when neither side has a quota
    (it then carries the quota number, e.g. "Kuota 395")."""
    return (a.available == b.available and a.price == b.price
            and (a.status == b.status or a.quota is not None or b.quota is not None))


def _describe(c: TicketClass | None) -> str:
    if c is None:
        return "—"
    if c.quota is not None:
        return "tersedia" if c.available else c.status
    return c.status


def _quota_dropped(a: TicketClass, b: TicketClass, below: int) -> bool:
    return (below > 0 and b.available and a.quota is not None and b.quota is not None
            and a.quota >= below > b.quota)


def compare_schedule(old: Schedule, new: Schedule, quota_below: int = 0) -> list[str]:
    details = []
    if old.departure != new.departure:
        details.append(f"departure {old.departure_text} → {new.departure_text}")
    if (old.ship or "") != (new.ship or ""):
        details.append(f"ship {old.ship or '—'} → {new.ship or '—'}")
    old_classes = {c.name: c for c in _relevant(old.classes)}
    new_classes = {c.name: c for c in _relevant(new.classes)}
    for name in sorted(set(old_classes) | set(new_classes)):
        a, b = old_classes.get(name), new_classes.get(name)
        if a is not None and b is not None and _same_state(a, b):
            if _quota_dropped(a, b, quota_below):
                details.append(f"{name}: kuota {a.quota} → {b.quota} (below {quota_below})")
            continue
        if a is not None and b is not None and a.available == b.available and a.price != b.price \
                and (a.quota is not None or a.status == b.status):
            details.append(f"{name}: price {a.price} → {b.price}")
        else:
            details.append(f"{name}: {_describe(a)} → {_describe(b)}")
    if old.match_available != new.match_available and not details:
        details.append("bookable" if new.match_available else "no longer bookable")
    return details


def diff_schedules(
    previous: list[Schedule],
    current: list[Schedule],
    scopes: set[tuple[str, str | None]],
    now: datetime,
    window: tuple[date, date],
    quota_below: int = 0,
) -> Diff:
    """Diff the ``(provider, trip)`` scopes fetched successfully this run; others are left alone."""
    def live(s: Schedule) -> bool:
        return in_window(datetime.fromisoformat(s.departure), now, window)

    old = {s.id: s for s in previous if (s.provider, s.trip) in scopes and live(s)}
    new = {s.id: s for s in current if (s.provider, s.trip) in scopes}
    result = Diff()
    for sid, s in new.items():
        if sid not in old:
            result.added.append(s)
        else:
            details = compare_schedule(old[sid], s, quota_below)
            if details:
                result.changed.append(Change(s, details))
    result.removed = [s for sid, s in old.items() if sid not in new]
    for lst in (result.added, result.removed):
        lst.sort(key=lambda s: s.departure)
    result.changed.sort(key=lambda c: c.schedule.departure)
    return result
