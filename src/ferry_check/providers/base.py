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


class Provider(ABC):
    key: str
    name: str
    url: str

    def __init__(self, config: Config, session=None):
        self.config = config
        self.session = session

    @abstractmethod
    def fetch_schedules(self) -> tuple[str, list[Schedule]]:
        """Return ``(route label, schedules inside the configured window)``."""

    def in_window(self, dt: datetime) -> bool:
        return in_window(dt, self.config.now, self.config.window)

    def run(self) -> ProviderResult:
        result = ProviderResult(key=self.key, name=self.name, url=self.url, fetched_at=iso(self.config.now))
        try:
            route, schedules = self.fetch_schedules()
        except Exception as exc:  # report every failure as provider status, never crash the run
            log.exception("%s failed", self.key)
            result.status = "error"
            result.error = f"{type(exc).__name__}: {exc}"[:500]
            return result
        result.route = route
        result.schedules = sorted(schedules, key=lambda s: s.departure)
        return result
