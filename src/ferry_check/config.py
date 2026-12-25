"""Configuration loaded from environment variables (GitHub Actions secrets)."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta, timezone
from typing import Mapping

from ferry_check.catalog import Route, UnknownLocation, find_routes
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
class Query:
    """What the user wants to travel with. Shared by all providers."""

    origin: str
    destination: str
    passengers: Passengers
    vehicle_class: str = ""  # code from matching.VEHICLE_CLASSES, e.g. "IVA"; empty: foot passenger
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
    providers: tuple[str, ...]  # providers that sell the route, in PROVIDERS order
    window_days: int
    routes: dict[str, list[Route]]  # provider -> catalog routes between ORIGIN and DESTINATION
    ferizy: FerizySettings
    notify: NotifySettings
    notify_on_provider_error: bool = False
    pages_url: str = ""
    templates_dir: str = "templates/notify"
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
    try:
        vehicle_class = parse_vehicle_class(_str(env, "VEHICLE_CLASS"))
    except ValueError as exc:
        raise ConfigError(str(exc)) from exc
    query = Query(
        origin=origin,
        destination=destination,
        passengers=passengers,
        vehicle_class=vehicle_class,
        passenger_class=_str(env, "PASSENGER_CLASS"),
    )

    if not origin or not destination:
        raise ConfigError("ORIGIN and DESTINATION are required (see the location list in the README)")
    wanted = tuple(p.strip().lower() for p in _str(env, "PROVIDERS", ",".join(KNOWN_PROVIDERS)).split(",") if p.strip())
    unknown = set(wanted) - set(KNOWN_PROVIDERS)
    if unknown:
        raise ConfigError(f"Unknown PROVIDERS: {', '.join(sorted(unknown))}")
    try:
        found = find_routes(origin, destination)
    except UnknownLocation as exc:
        raise ConfigError(str(exc)) from exc
    routes = {p: found.get(p, []) for p in wanted if found.get(p)}
    if not routes:
        raise ConfigError(f"No provider sells {origin} → {destination} (checked: {', '.join(wanted)})")
    providers = tuple(routes)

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
        routes=routes,
        ferizy=ferizy,
        notify=notify,
        notify_on_provider_error=_bool(env, "NOTIFY_ON_PROVIDER_ERROR", False),
        pages_url=pages_url,
        templates_dir=_str(env, "TEMPLATES_DIR", "templates/notify"),
        timeout=_float(env, "HTTP_TIMEOUT", 30.0),
    )
