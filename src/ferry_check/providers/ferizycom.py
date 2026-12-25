"""ferizy.com (ASDP main crossings): hourly check-in slots with quota, fare and class check."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from ferry_check.matching import vehicle_matches
from ferry_check.models import Schedule, TicketClass
from ferry_check.providers.base import Provider, ProviderError
from ferry_check.providers.ferizycom_api import INVALID_DATE, NOT_AVAILABLE, OK, FerizyComApi
from ferry_check.timeutil import format_id, iso, zone_for_province

log = logging.getLogger(__name__)

BOOKING_URL = "https://ferizy.com/"
FOOT, VEHICLE = "1", "2"  # service ids
MAX_PASSENGERS = 10  # the site's max_booking_passanger
FARE_PROBES = 3  # slots tried per service before a class is declared not carried


@dataclass
class Slot:
    dt: datetime
    start: str  # "10:00:00"
    end: str
    quota: int
    disabled: bool
    countdown: str


@dataclass
class Fare:
    vehicle: int | None  # per vehicle, None for foot passengers
    vehicle_label: str
    adult: int | None  # per adult passenger
    adult_label: str


def parse_slots(res: dict, day: date, tz) -> list[Slot]:
    """Hourly slots from ``timesandkuota``; an unopened date gives ``[]``."""
    code = res.get("code")
    if code == INVALID_DATE:
        return []
    if code != OK:
        raise ProviderError(f"ferizy.com slots {day}: {res.get('message') or code}")
    slots = []
    for t in res.get("times") or []:
        parts = str(t.get("id") or "").split("-")
        if len(parts) < 2:
            continue
        start, end = parts[0], parts[1]
        try:
            dt = datetime.fromisoformat(f"{day.isoformat()}T{start}").replace(tzinfo=tz)
        except ValueError:
            continue
        try:
            quota = int(t.get("kuota") if t.get("kuota") not in (None, "") else parts[2])
        except (IndexError, ValueError):
            quota = 0
        slots.append(Slot(dt, start, end, quota, bool(t.get("disabled")), str(t.get("countdown") or "").strip()))
    return slots


def parse_fare(res: dict) -> Fare | None:
    """``None`` when the crossing does not sell this slot (e.g. vehicle class not carried)."""
    code = res.get("code")
    if code == NOT_AVAILABLE:
        return None
    if code != OK:
        raise ProviderError(f"ferizy.com fare: {res.get('message') or code}")
    fare = (res.get("data") or {}).get("fare") or {}
    vehicle, adult = fare.get("vehicle") or {}, fare.get("adult") or {}
    return Fare(
        vehicle=int(vehicle["amount"]) if vehicle.get("amount") is not None else None,
        vehicle_label=str(vehicle.get("label") or "").strip(),
        adult=int(adult["amount"]) if adult.get("amount") is not None else None,
        adult_label="Dewasa",
    )


def vehicle_class_id(classes: list[dict], code: str) -> tuple[str, str]:
    """``(site id, name)`` of the configured vehicle class, e.g. ``("9", "GOLONGAN IVA")``."""
    for v in classes:
        if vehicle_matches(code, str(v.get("name") or "")):
            return str(v["id"]), str(v["name"]).strip()
    names = ", ".join(str(v.get("name")) for v in classes)
    raise ProviderError(f"Vehicle class {code!r} not offered by ferizy.com. Available: {names}")


class FerizyComProvider(Provider):
    key = "ferizycom"
    name = "Ferizy (ferizy.com)"
    url = BOOKING_URL

    def setup(self):
        api = FerizyComApi(self.session, self.config.timeout, self.config.ferizy.request_delay)
        init = api.init()
        if init.get("code") != OK:
            raise ProviderError(f"ferizy.com init: {init.get('message')}")
        q = self.config.query
        if q.passengers.total > MAX_PASSENGERS:
            raise ProviderError(f"ferizy.com sells at most {MAX_PASSENGERS} passengers per booking")
        vehicle = vehicle_class_id(init.get("vehicle_class") or [], q.vehicle_class) if q.vehicle_class else None
        last = str((init.get("config") or {}).get("max_booking_date") or "")[:10]
        max_date = date.fromisoformat(last) if last else None
        return api, vehicle, max_date

    def _days(self, max_date: date | None) -> list[date]:
        start, end = self.config.window
        if max_date:
            end = min(end, max_date)  # later days are not open for booking yet
        return [start + timedelta(days=i) for i in range((end - start).days + 1)]

    def fetch_route(self, ctx, trip, route) -> list[Schedule]:
        api, vehicle, max_date = ctx
        origin_id, destination_id = route.route_id.split("-")
        tz = zone_for_province(route.origin_province)
        service = VEHICLE if vehicle else FOOT
        pax = self.config.query.passengers
        schedules, rejected_services = [], []
        for ship_class in api.ship_classes(origin_id, destination_id):
            cls_id, cls_name = str(ship_class["id"]), str(ship_class.get("text") or "").strip()
            base = {"service_id": service, "origin": origin_id, "destination": destination_id, "ship_class": cls_id}
            if vehicle:
                base["vehicle_class_id"] = vehicle[0]
            slots = []
            for day in self._days(max_date):
                slots += [s for s in parse_slots(api.slots({**base, "depart_date": day.isoformat()}), day, tz)
                          if self.in_window(s.dt)]
            if not slots:
                continue  # nothing published for this service yet

            fare, rejected = None, 0
            for s in [s for s in slots if not s.disabled and s.quota > 0][:FARE_PROBES]:
                fare = parse_fare(api.fare({
                    "origin": origin_id, "destination": destination_id, "ship_class": cls_id,
                    "service": service, "servicemobile": service, "golongan_kendaraan": "",
                    "vehicle_class": vehicle[0] if vehicle else "0",
                    "depart_date": s.dt.date().isoformat(), "depart_time": f"{s.start}-{s.end}-{s.quota}",
                    "depart_time_start": s.start, "depart_time_end": s.end, "kuota": str(s.quota),
                    "adult": str(pax.adult), "elder": "0", "child": str(pax.child), "infant": str(pax.infant),
                }))
                if fare:
                    break
                rejected += 1
            if rejected and not fare:
                rejected_services.append(cls_name)  # this service does not carry the vehicle class
                continue
            schedules += [self._schedule(route, cls_id, cls_name, s, fare, vehicle) for s in slots]
        if rejected_services and not schedules:
            what = vehicle[1] if vehicle else "foot passengers"
            raise ProviderError(f"ferizy.com does not sell {what} on {route.label} "
                                f"({', '.join(rejected_services)}): GAGAL. JADWAL TIDAK TERSEDIA")
        return schedules

    def _schedule(self, route, cls_id, cls_name, s: Slot, fare: Fare | None, vehicle) -> Schedule:
        ok = not s.disabled and s.quota > 0
        status = f"Kuota {s.quota}" if ok else (s.countdown or ("Kuota Telah Habis" if s.quota <= 0 else "Ditutup"))
        main = vehicle[1] if vehicle else "Pejalan Kaki"
        price = (fare.vehicle if vehicle else fare.adult) if fare else None
        classes = [TicketClass(name=main, status=status, available=ok, price=price, quota=s.quota, matches=True)]
        if vehicle and fare and fare.adult is not None:
            classes.append(TicketClass(name=fare.adult_label, status=status, available=ok, price=fare.adult,
                                       matches=True))
        return Schedule(
            id=f"ferizycom:{route.route_id}:{cls_id}:{s.dt.date().isoformat()}T{s.start[:5]}",
            provider=self.key,
            route=route.label,
            origin_port=route.origin,
            destination_port=route.destination,
            ship=cls_name or None,
            departure=iso(s.dt),
            departure_text=format_id(s.dt),
            booking_url=BOOKING_URL,
            classes=classes,
            match_available=ok,
        )
