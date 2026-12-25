"""Configuration loaded from environment variables (GitHub Actions secrets)."""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta, timezone
from typing import Mapping

from ferry_check.catalog import Route, UnknownLocation, find_routes, resolve_location
from ferry_check.matching import parse_vehicle_class

WIB = timezone(timedelta(hours=7), "WIB")


class ConfigError(ValueError):
    pass


def _str(env: Mapping[str, str], key: str, default: str = "") -> str:
    return (env.get(key) or default).strip()


def _int(env: Mapping[str, str], key: str, default: int) -> int:
    raw = _str(env, key)
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError as exc:
        raise ConfigError(f"{key} must be an integer, got {raw!r}") from exc


def _float(env: Mapping[str, str], key: str, default: float) -> float:
    raw = _str(env, key)
    if not raw:
        return default
    try:
        return float(raw)
    except ValueError as exc:
        raise ConfigError(f"{key} must be a number, got {raw!r}") from exc


def _bool(env: Mapping[str, str], key: str, default: bool) -> bool:
    raw = _str(env, key).lower()
    if not raw:
        return default
    if raw in {"1", "true", "yes", "on"}:
        return True
    if raw in {"0", "false", "no", "off"}:
        return False
    raise ConfigError(f"{key} must be true/false, got {raw!r}")


@dataclass(frozen=True)
class Passengers:
    adult: int = 1
    child: int = 0
    infant: int = 0

    @property
    def total(self) -> int:
        return self.adult + self.child + self.infant


@dataclass(frozen=True)
class Trip:
    """One origin → destination leg and the provider routes that serve it."""

    origin: str
    destination: str
    routes: dict[str, list[Route]]  # provider -> catalog routes

    @property
    def label(self) -> str:
        return f"{self.origin} → {self.destination}"

    @property
    def id(self) -> str:
        return re.sub(r"[^a-z0-9]+", "-", f"{self.origin} {self.destination}".lower()).strip("-")

    def as_dict(self) -> dict:
        return {
            "id": self.id,
            "label": self.label,
            "origin": self.origin,
            "destination": self.destination,
            "routes": [{"provider": p, "label": r.label} for p, rs in self.routes.items() for r in rs],
        }


_TRIP_SEP = re.compile(r"\s*(?:→|->|>|-|–|\bto\b)\s*", re.IGNORECASE)


def parse_trips(text: str) -> list[tuple[str, str]]:
    """``"Banyuwangi > Bali; Bali > Lombok"`` → ``[("Banyuwangi", "Bali"), ("Bali", "Lombok")]``.

    Trips are separated by ``,``, ``;`` or new lines; origin and destination by ``-``,
    ``>``, ``->``, ``→`` or ``to`` (no location name contains a comma or a dash).
    """
    trips = []
    for part in re.split(r"[,;\n]+", text or ""):
        if not part.strip():
            continue
        bits = _TRIP_SEP.split(part.strip())
        if len(bits) != 2 or not all(b.strip() for b in bits):
            raise ConfigError(f"Cannot read trip {part.strip()!r}. Write it as 'Origin - Destination'")
        trips.append((bits[0].strip(), bits[1].strip()))
    return trips


@dataclass(frozen=True)
class Query:
    """Who travels: shared by every trip and provider."""

    passengers: Passengers
    vehicle_class: str = ""  # code from matching.VEHICLE_CLASSES, e.g. "IVA"; empty: foot passenger
    passenger_class: str = ""  # optional substring filter, e.g. "Eco" or "VIP"

    def as_dict(self, trips: list[Trip] | None = None) -> dict:
        return {
            "trips": [t.label for t in trips or []],
            "passengers": {
                "adult": self.passengers.adult,
                "child": self.passengers.child,
                "infant": self.passengers.infant,
            },
            "vehicle_class": self.vehicle_class or None,
            "passenger_class": self.passenger_class or None,
        }


@dataclass(frozen=True)
class FerizySettings:
    email: str = ""
    request_delay: float = 0.3
    max_slots: int = 200


NOTIFY_TYPES = ("pushover", "discord", "slack", "webhook")


@dataclass(frozen=True)
class NotifySettings:
    types: tuple[str, ...] = ()  # channels to use, see NOTIFY_TYPES
    pushover_token: str = ""
    pushover_user: str = ""
    pushover_webhook_url: str = ""
    pushover_device: str = ""
    pushover_priority: int = 0
    discord_webhook_url: str = ""
    slack_webhook_url: str = ""
    webhook_url: str = ""
    webhook_headers: dict[str, str] = field(default_factory=dict)

    @property
    def enabled(self) -> bool:
        return bool(self.types)

    def configured(self) -> dict[str, bool]:
        return {
            "pushover": bool(self.pushover_webhook_url or (self.pushover_token and self.pushover_user)),
            "discord": bool(self.discord_webhook_url),
            "slack": bool(self.slack_webhook_url),
            "webhook": bool(self.webhook_url),
        }


_NOTIFY_NEEDS = {
    "pushover": "PUSHOVER_WEBHOOK_URL, or PUSHOVER_TOKEN and PUSHOVER_USER",
    "discord": "DISCORD_WEBHOOK_URL",
    "slack": "SLACK_WEBHOOK_URL",
    "webhook": "WEBHOOK_URL",
}


def _load_notify(env: Mapping[str, str]) -> NotifySettings:
    raw_headers = _str(env, "WEBHOOK_HEADERS")
    try:
        headers = json.loads(raw_headers) if raw_headers else {}
        if not isinstance(headers, dict):
            raise ValueError
    except ValueError as exc:
        raise ConfigError('WEBHOOK_HEADERS must be a JSON object, e.g. {"Authorization": "Bearer x"}') from exc
    base = NotifySettings(
        pushover_token=_str(env, "PUSHOVER_TOKEN"),
        pushover_user=_str(env, "PUSHOVER_USER"),
        pushover_webhook_url=_str(env, "PUSHOVER_WEBHOOK_URL"),
        pushover_device=_str(env, "PUSHOVER_DEVICE"),
        pushover_priority=_int(env, "PUSHOVER_PRIORITY", 0),
        discord_webhook_url=_str(env, "DISCORD_WEBHOOK_URL"),
        slack_webhook_url=_str(env, "SLACK_WEBHOOK_URL"),
        webhook_url=_str(env, "WEBHOOK_URL"),
        webhook_headers={str(k): str(v) for k, v in headers.items()},
    )
    configured = base.configured()
    raw = _str(env, "NOTIFY_TYPE").lower()
    if raw in ("", "auto"):
        types = tuple(t for t in NOTIFY_TYPES if configured[t])
    elif raw == "none":
        types = ()
    else:
        types = tuple(dict.fromkeys(t.strip() for t in raw.split(",") if t.strip()))
        unknown = [t for t in types if t not in NOTIFY_TYPES]
        if unknown:
            raise ConfigError(f"Unknown NOTIFY_TYPE {', '.join(unknown)}. Use: {', '.join(NOTIFY_TYPES)}")
        missing = [f"{t} needs {_NOTIFY_NEEDS[t]}" for t in types if not configured[t]]
        if missing:
            raise ConfigError("; ".join(missing))
    return replace(base, types=types)


@dataclass(frozen=True)
class Config:
    query: Query
    providers: tuple[str, ...]  # providers serving at least one trip, in PROVIDERS order
    window_days: int
    trips: list[Trip]
    ferizy: FerizySettings
    notify: NotifySettings
    notify_on_provider_error: bool = False
    notify_quota_below: int = 0  # 0 = off; else notify when a class's quota drops below this
    pages_url: str = ""
    templates_dir: str = "templates/notify"
    timeout: float = 30.0
    now: datetime = field(default_factory=lambda: datetime.now(WIB))

    def provider_routes(self, provider: str) -> list[tuple[Trip, Route]]:
        """``(trip, route)`` pairs for one provider; a route shared by two trips counts once."""
        seen, pairs = set(), []
        for trip in self.trips:
            for route in trip.routes.get(provider, []):
                if route.route_id not in seen:
                    seen.add(route.route_id)
                    pairs.append((trip, route))
        return pairs

    @property
    def window(self) -> tuple[date, date]:
        start = self.now.astimezone(WIB).date()
        return start, start + timedelta(days=self.window_days - 1)


KNOWN_PROVIDERS = ("alp", "ferizy", "ferizycom")


def load_trips(env: Mapping[str, str], providers: tuple[str, ...]) -> list[Trip]:
    """Trips from ``TRIPS``, or the single ``ORIGIN`` / ``DESTINATION`` pair."""
    raw = _str(env, "TRIPS")
    if raw:
        pairs = parse_trips(raw)
    elif _str(env, "ORIGIN") and _str(env, "DESTINATION"):
        pairs = [(_str(env, "ORIGIN"), _str(env, "DESTINATION"))]
    else:
        raise ConfigError("Set TRIPS (e.g. 'Banyuwangi - Bali; Bali - Lombok') or ORIGIN and DESTINATION")
    trips, ids = [], set()
    for origin, destination in pairs:
        try:
            found = find_routes(origin, destination)
            canonical = (resolve_location(origin)[0], resolve_location(destination)[0])
        except UnknownLocation as exc:
            raise ConfigError(str(exc)) from exc
        routes = {p: found[p] for p in providers if found.get(p)}
        if not routes:
            raise ConfigError(f"No provider sells {origin} → {destination} (checked: {', '.join(providers)})")
        # a location name gets its canonical spelling; a port name is kept as typed
        names = [c if _same(typed, c) else typed for typed, c in zip((origin, destination), canonical)]
        trip = Trip(names[0], names[1], routes)
        if trip.id in ids:
            raise ConfigError(f"Trip {trip.label} is listed twice")
        ids.add(trip.id)
        trips.append(trip)
    return trips


def _same(typed: str, canonical: str) -> bool:
    return typed.strip().lower() == canonical.strip().lower()


def load_config(env: Mapping[str, str] | None = None) -> Config:
    env = os.environ if env is None else env

    passengers = Passengers(
        adult=_int(env, "PASSENGERS_ADULT", _int(env, "PASSENGERS", 1)),
        child=_int(env, "PASSENGERS_CHILD", 0),
        infant=_int(env, "PASSENGERS_INFANT", 0),
    )
    if passengers.total < 1:
        raise ConfigError("At least one passenger is required")
    try:
        vehicle_class = parse_vehicle_class(_str(env, "VEHICLE_CLASS"))
    except ValueError as exc:
        raise ConfigError(str(exc)) from exc
    query = Query(
        passengers=passengers,
        vehicle_class=vehicle_class,
        passenger_class=_str(env, "PASSENGER_CLASS"),
    )

    wanted = tuple(p.strip().lower() for p in _str(env, "PROVIDERS", ",".join(KNOWN_PROVIDERS)).split(",") if p.strip())
    unknown = set(wanted) - set(KNOWN_PROVIDERS)
    if unknown:
        raise ConfigError(f"Unknown PROVIDERS: {', '.join(sorted(unknown))}")
    trips = load_trips(env, wanted)
    providers = tuple(p for p in wanted if any(t.routes.get(p) for t in trips))

    ferizy = FerizySettings(
        email=_str(env, "FERIZY_EMAIL"),
        request_delay=_float(env, "FERIZY_REQUEST_DELAY", 0.3),
        max_slots=_int(env, "FERIZY_MAX_SLOTS", 200),
    )

    notify = _load_notify(env)

    pages_url = _str(env, "PAGES_URL")
    repo = _str(env, "GITHUB_REPOSITORY")
    if not pages_url and "/" in repo:
        owner, name = repo.split("/", 1)
        pages_url = f"https://{owner.lower()}.github.io/{name}/"

    window_days = _int(env, "WINDOW_DAYS", 7)
    if not 1 <= window_days <= 31:
        raise ConfigError("WINDOW_DAYS must be between 1 and 31")

    return Config(
        query=query,
        providers=providers,
        window_days=window_days,
        trips=trips,
        ferizy=ferizy,
        notify=notify,
        notify_on_provider_error=_bool(env, "NOTIFY_ON_PROVIDER_ERROR", False),
        notify_quota_below=max(0, _int(env, "NOTIFY_QUOTA_BELOW", 0)),
        pages_url=pages_url,
        templates_dir=_str(env, "TEMPLATES_DIR", "templates/notify"),
        timeout=_float(env, "HTTP_TIMEOUT", 30.0),
    )
