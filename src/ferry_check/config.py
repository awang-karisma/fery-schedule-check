"""Configuration loaded from environment variables (GitHub Actions secrets)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from typing import Mapping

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
class Query:
    """What the user wants to travel with. Shared by all providers."""

    origin: str
    destination: str
    passengers: Passengers
    vehicle_class: str = ""  # empty: foot passenger
    passenger_class: str = ""  # optional substring filter, e.g. "Eco" or "VIP"

    def as_dict(self) -> dict:
        return {
            "origin": self.origin,
            "destination": self.destination,
            "passengers": {
                "adult": self.passengers.adult,
                "child": self.passengers.child,
                "infant": self.passengers.infant,
            },
            "vehicle_class": self.vehicle_class or None,
            "passenger_class": self.passenger_class or None,
        }


@dataclass(frozen=True)
class AlpSettings:
    origin: str
    destination: str
    route: str = ""  # slug or URL override, e.g. "banyuwangi-ke-lombok-63"


@dataclass(frozen=True)
class FerizySettings:
    origin: str
    destination: str
    route_id: str = ""
    email: str = ""
    request_delay: float = 0.3
    max_slots: int = 200


@dataclass(frozen=True)
class PushoverSettings:
    webhook_url: str = ""
    token: str = ""
    user: str = ""
    device: str = ""
    priority: int = 0

    @property
    def enabled(self) -> bool:
        return bool(self.webhook_url or (self.token and self.user))


@dataclass(frozen=True)
class Config:
    query: Query
    providers: tuple[str, ...]
    window_days: int
    alp: AlpSettings
    ferizy: FerizySettings
    pushover: PushoverSettings
    notify_on_provider_error: bool = False
    pages_url: str = ""
    timeout: float = 30.0
    now: datetime = field(default_factory=lambda: datetime.now(WIB))

    @property
    def window(self) -> tuple[date, date]:
        start = self.now.astimezone(WIB).date()
        return start, start + timedelta(days=self.window_days - 1)


KNOWN_PROVIDERS = ("alp", "ferizy")


def load_config(env: Mapping[str, str] | None = None) -> Config:
    env = os.environ if env is None else env

    origin = _str(env, "ORIGIN")
    destination = _str(env, "DESTINATION")
    passengers = Passengers(
        adult=_int(env, "PASSENGERS_ADULT", _int(env, "PASSENGERS", 1)),
        child=_int(env, "PASSENGERS_CHILD", 0),
        infant=_int(env, "PASSENGERS_INFANT", 0),
    )
    if passengers.total < 1:
        raise ConfigError("At least one passenger is required")
    query = Query(
        origin=origin,
        destination=destination,
        passengers=passengers,
        vehicle_class=_str(env, "VEHICLE_CLASS"),
        passenger_class=_str(env, "PASSENGER_CLASS"),
    )

    providers = tuple(
        p.strip().lower() for p in _str(env, "PROVIDERS", "alp,ferizy").split(",") if p.strip()
    )
    unknown = set(providers) - set(KNOWN_PROVIDERS)
    if unknown:
        raise ConfigError(f"Unknown PROVIDERS: {', '.join(sorted(unknown))}")

    alp = AlpSettings(
        origin=_str(env, "ALP_ORIGIN", origin),
        destination=_str(env, "ALP_DESTINATION", destination),
        route=_str(env, "ALP_ROUTE"),
    )
    ferizy = FerizySettings(
        origin=_str(env, "FERIZY_ORIGIN", origin),
        destination=_str(env, "FERIZY_DESTINATION", destination),
        route_id=_str(env, "FERIZY_ROUTE_ID"),
        email=_str(env, "FERIZY_EMAIL"),
        request_delay=_float(env, "FERIZY_REQUEST_DELAY", 0.3),
        max_slots=_int(env, "FERIZY_MAX_SLOTS", 200),
    )
    if "alp" in providers and not alp.route and not (alp.origin and alp.destination):
        raise ConfigError("ALP needs ALP_ROUTE, or ORIGIN and DESTINATION (or ALP_ORIGIN/ALP_DESTINATION)")
    if "ferizy" in providers and not ferizy.route_id and not (ferizy.origin and ferizy.destination):
        raise ConfigError(
            "Ferizy needs FERIZY_ROUTE_ID, or ORIGIN and DESTINATION (or FERIZY_ORIGIN/FERIZY_DESTINATION)"
        )

    pushover = PushoverSettings(
        webhook_url=_str(env, "PUSHOVER_WEBHOOK_URL"),
        token=_str(env, "PUSHOVER_TOKEN"),
        user=_str(env, "PUSHOVER_USER"),
        device=_str(env, "PUSHOVER_DEVICE"),
        priority=_int(env, "PUSHOVER_PRIORITY", 0),
    )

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
        alp=alp,
        ferizy=ferizy,
        pushover=pushover,
        notify_on_provider_error=_bool(env, "NOTIFY_ON_PROVIDER_ERROR", False),
        pages_url=pages_url,
        timeout=_float(env, "HTTP_TIMEOUT", 30.0),
    )
