"""Provider-neutral data model, serialised as documented in docs/data-schema.md."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class TicketClass:
    name: str
    status: str
    available: bool
    price: int | None = None
    quota: int | None = None
    matches: bool = False

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "TicketClass":
        return cls(
            name=d["name"],
            status=d.get("status", ""),
            available=bool(d.get("available")),
            price=d.get("price"),
            quota=d.get("quota"),
            matches=bool(d.get("matches")),
        )


@dataclass
class Schedule:
    id: str
    provider: str
    route: str
    departure: str  # ISO 8601 with offset
    departure_text: str
    classes: list[TicketClass] = field(default_factory=list)
    origin_port: str | None = None
    destination_port: str | None = None
    ship: str | None = None
    arrival: str | None = None
    arrival_text: str | None = None
    booking_url: str | None = None
    stale: bool = False
    match_available: bool = False
    trip: str | None = None  # Trip.id

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Schedule":
        data = dict(d)
        data["classes"] = [TicketClass.from_dict(c) for c in d.get("classes", [])]
        known = set(cls.__dataclass_fields__)
        return cls(**{k: v for k, v in data.items() if k in known})


@dataclass
class ProviderResult:
    key: str
    name: str
    url: str
    fetched_at: str  # ISO 8601
    status: str = "ok"  # "ok" | "error"
    error: str | None = None
    route: str | None = None
    schedules: list[Schedule] = field(default_factory=list)
    ok_trips: set[str] = field(default_factory=set)  # trip ids fetched successfully
    trip_errors: dict[str, str] = field(default_factory=dict)  # trip id -> error
    trip_notes: dict[str, str] = field(default_factory=dict)  # trip id -> ticket not offered on its route

    @property
    def ok(self) -> bool:
        """At least one route worked (``error`` may still describe failed trips)."""
        return self.status == "ok"

    def info(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "status": self.status,
            "error": self.error,
            "fetched_at": self.fetched_at,
            "route": self.route,
            "url": self.url,
        }
