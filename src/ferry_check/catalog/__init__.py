"""Route catalog: one set of location names, mapped to each provider's own routes.

``routes.json`` holds every route the providers sell (refresh it with
``python -m ferry_check catalog --refresh``); ``locations.py`` groups provider stops into
the locations users type in ``ORIGIN`` / ``DESTINATION``.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from functools import lru_cache
from importlib import resources
from pathlib import Path

from ferry_check.catalog.locations import GROUPS

ROUTES_FILE = "routes.json"
PROVIDERS = ("alp", "ferizy", "ferizycom")
PROVIDER_NAMES = {"alp": "ALP", "ferizy": "Ferizy Trip", "ferizycom": "Ferizy"}


class UnknownLocation(ValueError):
    pass


@dataclass(frozen=True)
class Route:
    provider: str
    route_id: str  # ALP id; Ferizy Trip route id; ferizy.com "<origin id>-<destination id>"
    origin: str
    destination: str
    slug: str | None = None  # ALP
    origin_province: str | None = None  # Ferizy Trip / ferizy.com, for the local time zone

    @property
    def label(self) -> str:
        return f"{self.origin} → {self.destination}"


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()


@lru_cache(maxsize=1)
def load_routes() -> dict[str, list[Route]]:
    data = json.loads(resources.files(__package__).joinpath(ROUTES_FILE).read_text(encoding="utf-8"))
    return {
        provider: [Route(provider, str(r["route_id"]), r["origin"], r["destination"], slug=r.get("slug"),
                         origin_province=r.get("origin_province")) for r in data.get(provider, [])]
        for provider in PROVIDERS
    }


@lru_cache(maxsize=1)
def locations() -> dict[str, dict[str, set[str]]]:
    """location name -> {provider: {stop names}}; ungrouped stops become their own location."""
    result: dict[str, dict[str, set[str]]] = {
        name: {p: set(stops) for p, stops in groups.items()} for name, groups in GROUPS.items()
    }
    grouped = {(p, stop) for g in GROUPS.values() for p, stops in g.items() for stop in stops}
    for provider, routes in load_routes().items():
        for r in routes:
            for stop in (r.origin, r.destination):
                if (provider, stop) not in grouped:
                    result.setdefault(stop, {}).setdefault(provider, set()).add(stop)
    return result


def resolve_location(name: str) -> tuple[str, dict[str, set[str]]]:
    """Return ``(location, {provider: stops})``. A port name selects only that port."""
    wanted = _norm(name)
    locs = locations()
    for loc, stops in locs.items():
        if _norm(loc) == wanted:
            return loc, stops
    for loc, stops in locs.items():
        for provider, names in stops.items():
            for stop in names:
                if _norm(stop) == wanted:
                    return loc, {provider: {stop}}
    raise UnknownLocation(f"Unknown location {name!r}. See the location list in the README "
                          f"or run: python -m ferry_check catalog")


def find_routes(origin: str, destination: str) -> dict[str, list[Route]]:
    """Every provider route between the two locations, by provider (possibly empty)."""
    _, o_stops = resolve_location(origin)
    _, d_stops = resolve_location(destination)
    found = {}
    for provider, routes in load_routes().items():
        o, d = o_stops.get(provider, set()), d_stops.get(provider, set())
        found[provider] = [r for r in routes if r.origin in o and r.destination in d]
    return found


def routes_table() -> list[tuple[str, str, dict[str, list[str]]]]:
    """``(origin location, destination location, {provider: [port → port labels]})`` for docs."""
    stop_to_loc = {(p, s): loc for loc, groups in locations().items() for p, stops in groups.items() for s in stops}
    pairs: dict[tuple[str, str], dict[str, list[str]]] = {}
    for provider, routes in load_routes().items():
        for r in routes:
            key = (stop_to_loc[(provider, r.origin)], stop_to_loc[(provider, r.destination)])
            pairs.setdefault(key, {p: [] for p in PROVIDERS})[provider].append(r.label)
    return [(o, d, {p: sorted(v[p]) for p in PROVIDERS}) for (o, d), v in sorted(pairs.items())]


def routes_path() -> Path:
    return Path(__file__).with_name(ROUTES_FILE)
