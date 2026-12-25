"""Rebuild ``routes.json`` from every provider (development command, not run in Actions)."""

from __future__ import annotations

import json
import logging
from pathlib import Path

from ferry_check.http import check, new_session
from ferry_check.providers import alp
from ferry_check.providers.ferizy_api import FerizyApi
from ferry_check.providers.ferizycom_api import FerizyComApi

log = logging.getLogger(__name__)


def _city(slug_part: str) -> str:
    return slug_part.replace("-", " ").title()


def fetch_alp_routes(session=None) -> list[dict]:
    session = session or new_session()
    pages = []
    for path in ("/lintasan", "/", "/pelabuhan"):
        r = session.get(alp.BASE + path)
        check(r, f"ALP {path}")
        pages.append(r.text)
    routes = []
    for route in alp.find_routes(*pages):
        routes.append({"route_id": route.route_id, "slug": route.slug,
                       "origin": _city(route.origin), "destination": _city(route.destination)})
    return sorted(routes, key=lambda r: (r["origin"], r["destination"]))


def fetch_ferizy_routes(api: FerizyApi | None = None) -> list[dict]:
    api = api or FerizyApi(delay=0.3)
    routes = []
    for o in api.origins():
        for d in api.destinations(o["harbourId"]):
            routes.append({
                "route_id": str(d["routeId"]),
                "origin": o["harbourName"].strip(),
                "origin_province": o.get("province"),
                "destination": d["destination"].strip(),
                "destination_province": (d.get("destinationProvince") or "").strip() or None,
            })
    return sorted(routes, key=lambda r: (r["origin"], r["destination"]))


def _port(text: str) -> tuple[str, str | None]:
    """``"Ketapang, Jawa Timur"`` → ``("Ketapang", "Jawa Timur")``."""
    name, _, province = (text or "").partition(",")
    return name.strip(), province.strip() or None


def fetch_ferizycom_routes(api: FerizyComApi | None = None) -> list[dict]:
    api = api or FerizyComApi(delay=0.3)
    init = api.init()
    routes = []
    for o in init.get("origin") or []:
        if not o.get("id") or o.get("is_redirect"):  # "Pelabuhan Lainnya": a link to trip.ferizy.com
            continue
        origin, province = _port(o["text"])
        for d in api.destinations(str(o["id"])):
            destination, dest_province = _port(d["text"])
            routes.append({
                "route_id": f"{o['id']}-{d['id']}",
                "origin": origin,
                "origin_province": province,
                "destination": destination,
                "destination_province": dest_province,
            })
    return sorted(routes, key=lambda r: (r["origin"], r["destination"]))


def refresh(path: Path) -> dict:
    data = {"alp": fetch_alp_routes(), "ferizy": fetch_ferizy_routes(), "ferizycom": fetch_ferizycom_routes()}
    path.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    log.info("Wrote %s: %s", path, ", ".join(f"{len(v)} {k} routes" for k, v in data.items()))
    return data
