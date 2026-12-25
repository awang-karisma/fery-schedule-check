"""trip.ferizy.com (ASDP): check-in slots and per-class quota via the signed API."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime

from ferry_check.config import Query
from ferry_check.matching import vehicle_matches
from ferry_check.models import Schedule, TicketClass
from ferry_check.providers.base import Provider, ProviderError
from ferry_check.providers.ferizy_api import FerizyApi
from ferry_check.timeutil import format_id, iso, zone_for_province

log = logging.getLogger(__name__)

BOOKING_URL = "https://trip.ferizy.com/"


@dataclass
class FerizyRoute:
    route_id: str
    origin: str
    destination: str
    province: str | None  # origin province, for the local time zone


def _norm(s: str) -> str:
    return " ".join((s or "").lower().split())


def _pick(items: list[dict], key: str, wanted: str) -> dict | None:
    w = _norm(wanted)
    for exact in (True, False):
        for item in items:
            v = _norm(item.get(key, ""))
            if (exact and v == w) or (not exact and w and w in v):
                return item
    return None


def resolve_route(api: FerizyApi, origin: str, destination: str, route_id: str = "") -> FerizyRoute:
    origins = api.origins()
    o = _pick(origins, "harbourName", origin) if origin else None
    if route_id:
        return FerizyRoute(route_id, o["harbourName"] if o else origin, destination, o.get("province") if o else None)
    if not o:
        names = ", ".join(sorted({x["harbourName"] for x in origins}))
        raise ProviderError(f"Unknown Ferizy origin {origin!r}. Available: {names}")
    dests = api.destinations(o["harbourId"])
    d = _pick(dests, "destination", destination)
    if not d:
        names = ", ".join(x["destination"] for x in dests) or "none"
        raise ProviderError(f"No Ferizy route {o['harbourName']} → {destination!r}. Available: {names}")
    return FerizyRoute(str(d["routeId"]), o["harbourName"], d["destination"], o.get("province"))


def build_services(service_types: list[dict], query: Query) -> tuple[list[dict], str, str]:
    """Return ``(passengers payload, vehicle service id, label)`` for the ship/schedule call."""
    groups = {g.get("id"): g.get("detail") or [] for g in service_types}
    walkers = groups.get("pejalan-kaki", [])
    by_code = {}
    for s in walkers:
        by_code.setdefault((s.get("serviceCode") or "").upper(), s)
    pax = query.passengers
    adult, child, infant = pax.adult, pax.child, pax.infant
    if child and "ANAK" not in by_code:  # route sells no child tickets: children travel as adults
        adult, child = adult + child, 0
    passengers = []
    for code, count in (("DEWASA", adult), ("ANAK", child), ("BAYI", infant)):
        if count <= 0:
            continue
        svc = by_code.get(code)
        if not svc:
            raise ProviderError(f"Ferizy route has no {code} passenger service")
        passengers.append({"serviceId": str(svc["serviceId"]), "capacity": count})

    vehicle_id, label = "", "Pejalan Kaki"
    if query.vehicle_class:
        vehicles = groups.get("kendaraan", [])
        match = next(
            (v for v in vehicles
             if vehicle_matches(query.vehicle_class, v.get("serviceCode") or "")
             or vehicle_matches(query.vehicle_class, v.get("serviceName") or "")),
            None,
        )
        if not match:
            names = ", ".join(f"{v.get('serviceCode')} ({v.get('serviceName', '').strip()})" for v in vehicles)
            raise ProviderError(f"Vehicle class {query.vehicle_class!r} not on this Ferizy route. Available: {names}")
        vehicle_id, label = str(match["serviceId"]), match.get("serviceName", "").strip()
    return passengers, vehicle_id, label


def parse_ship_schedule(res: dict, label: str) -> tuple[list[TicketClass], bool]:
    if not res.get("status"):
        message = res.get("message") or res.get("ResponseMessage") or "Tidak tersedia"
        return [TicketClass(name=label, status=str(message), available=False, matches=True)], False
    classes = []
    for p in res.get("pricingDetails") or []:
        quota = int(p.get("quota") or 0)
        qty = int(p.get("quantity") or 0)
        price = p.get("price")
        classes.append(
            TicketClass(
                name=str(p.get("serviceName", "")).strip(),
                status=f"Kuota {quota}" if quota >= qty else f"Kuota {quota} (kurang dari {qty})",
                available=quota >= qty,
                price=int(price) if price is not None else None,
                quota=quota,
                matches=True,
            )
        )
    return classes, bool(classes) and all(c.available for c in classes)


class FerizyProvider(Provider):
    key = "ferizy"
    name = "Ferizy (trip.ferizy.com)"
    url = BOOKING_URL

    def fetch_schedules(self):
        cfg = self.config.ferizy
        api = FerizyApi(self.session, self.config.timeout, cfg.request_delay)
        route = resolve_route(api, cfg.origin, cfg.destination, cfg.route_id)
        tz = zone_for_province(route.province)
        passengers, vehicle_id, label = build_services(api.service_types(route.route_id), self.config.query)
        label_route = f"{route.origin} → {route.destination}"

        slots = []
        for slot in api.check_in_slots(route.route_id):
            try:
                dt = datetime.fromisoformat(f"{slot['dateDeparture']}T{slot['timeDeparture']}").replace(tzinfo=tz)
            except (KeyError, ValueError):
                continue
            if self.in_window(dt):
                slots.append((dt, slot))
        slots.sort(key=lambda x: x[0])
        if len(slots) > cfg.max_slots:
            log.warning("Ferizy: %d slots in window, checking the first %d", len(slots), cfg.max_slots)
            slots = slots[: cfg.max_slots]

        schedules = []
        for dt, slot in slots:
            body = {
                "email": cfg.email,
                "routeId": str(route.route_id),
                "departure": {
                    "scheduleId": str(slot["scheduleId"]),
                    "date": slot["dateDeparture"],
                    "time": f"{slot['timeDeparture']}:00",
                },
                "services": {"passengers": passengers, "vehicleId": vehicle_id},
            }
            classes, ok = parse_ship_schedule(api.ship_schedule(body), label)
            schedules.append(
                Schedule(
                    id=f"ferizy:{route.route_id}:{slot['scheduleId']}",
                    provider="ferizy",
                    route=label_route,
                    origin_port=route.origin,
                    destination_port=route.destination,
                    departure=iso(dt),
                    departure_text=format_id(dt),
                    booking_url=BOOKING_URL,
                    classes=classes,
                    match_available=ok,
                )
            )
        return label_route, schedules
