"""Provider interface."""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from datetime import datetime

from ferry_check.config import Config
from ferry_check.models import ProviderResult, Schedule
from ferry_check.timeutil import in_window, iso

log = logging.getLogger(__name__)


class ProviderError(RuntimeError):
    """A provider could not produce a result (network, parsing, unknown route...)."""


class NotOffered(ProviderError):
    """The route was checked fine but does not sell the requested ticket (e.g. the vehicle class).

    Reported as a trip note, not an error: the trip counts as checked, with no schedules.
    """


class Provider(ABC):
    key: str
    name: str
    url: str

    def __init__(self, config: Config, session=None):
        self.config = config
        self.session = session

    def setup(self):
        """Per-run shared state (session, API client) passed to every ``fetch_route`` call."""
        return None

    @abstractmethod
    def fetch_route(self, ctx, trip, route) -> list[Schedule]:
        """Schedules of one catalog route (any dates; the window is applied here)."""

    def in_window(self, dt: datetime) -> bool:
        return in_window(dt, self.config.now, self.config.window)

    def run(self) -> ProviderResult:
        """Fetch every route. A failing route only affects its own trip."""
        result = ProviderResult(key=self.key, name=self.name, url=self.url, fetched_at=iso(self.config.now))
        pairs = self.config.provider_routes(self.key)
        result.route = ", ".join(r.label for _, r in pairs)
        try:
            ctx = self.setup()
        except Exception as exc:  # never crash the run: report it as provider status
            log.exception("%s setup failed", self.key)
            result.status, result.error = "error", _describe(exc)
            return result
        for trip, route in pairs:
            try:
                found = self.fetch_route(ctx, trip, route)
            except NotOffered as exc:
                log.info("%s %s: %s", self.key, route.label, exc)
                note = f"{route.label}: {exc}"
                old = result.trip_notes.get(trip.id)
                result.trip_notes[trip.id] = f"{old}; {note}" if old else note
                result.ok_trips.add(trip.id)
                continue
            except Exception as exc:
                log.exception("%s %s failed", self.key, route.label)
                result.trip_errors[trip.id] = f"{route.label}: {_describe(exc)}"
                continue
            result.ok_trips.add(trip.id)
            for s in found:
                s.trip = trip.id
            result.schedules += [s for s in found if self.in_window(datetime.fromisoformat(s.departure))]
        result.schedules.sort(key=lambda s: s.departure)
        if result.trip_errors:
            result.error = "; ".join(result.trip_errors.values())[:500]
            if not result.ok_trips:
                result.status = "error"
        return result


def _describe(exc: Exception) -> str:
    return f"{type(exc).__name__}: {exc}"[:500]
