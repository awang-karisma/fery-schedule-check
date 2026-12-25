"""alp.co.id (PT Atosim Lampung Pelayaran): public Odoo route pages, no login needed.

Each route page (``/lintasan/<origin>-ke-<destination>-<id>``) lists the upcoming
departures with a status and price per ticket class.
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass
from datetime import datetime

from ferry_check.config import Query
from ferry_check.http import check, new_session
from ferry_check.matching import passenger_matches, vehicle_matches
from ferry_check.models import Schedule, TicketClass
from ferry_check.providers.base import Provider, ProviderError
from ferry_check.timeutil import iso, parse_id_datetime

BASE = "https://alp.co.id"

_ROUTE_LINK_RE = re.compile(r"(?:https://alp\.co\.id)?/lintasan/([a-z0-9-]+?-ke-[a-z0-9-]+?)-(\d+)\b")
_BLOCK_RE = re.compile(r'<div class="list-group-item[^"]*" id="schedule_(\w+)"')
_ROW_RE = re.compile(
    r"<tr>\s*<td>(?P<name>.*?)</td>\s*<td>(?P<status>.*?)</td>\s*<td[^>]*>(?P<price>.*?)</td>\s*</tr>",
    re.S,
)
_FREE_RE = re.compile(r"Gratis\s*(?:<span>)?\s*(\d+)", re.I)


def _text(fragment: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", fragment))).strip()


def _slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


@dataclass
class AlpRoute:
    slug: str  # banyuwangi-ke-lombok
    route_id: str

    @property
    def path(self) -> str:
        return f"/lintasan/{self.slug}-{self.route_id}"

    @property
    def origin(self) -> str:
        return self.slug.split("-ke-", 1)[0]

    @property
    def destination(self) -> str:
        return self.slug.split("-ke-", 1)[1]


def find_routes(*pages: str) -> list[AlpRoute]:
    seen: dict[str, AlpRoute] = {}
    for page in pages:
        for slug, rid in _ROUTE_LINK_RE.findall(page):
            seen.setdefault(f"{slug}-{rid}", AlpRoute(slug, rid))
    return list(seen.values())


def pick_route(routes: list[AlpRoute], origin: str, destination: str) -> AlpRoute:
    o, d = _slugify(origin), _slugify(destination)
    for exact in (True, False):
        for r in routes:
            if exact and r.origin == o and r.destination == d:
                return r
            if not exact and o in r.origin and d in r.destination:
                return r
    available = ", ".join(sorted({r.slug.replace("-ke-", " → ") for r in routes})) or "none"
    raise ProviderError(f"No ALP route for {origin} → {destination}. Available: {available}")


def parse_route_page(page: str, query: Query, url: str) -> tuple[str, list[Schedule]]:
    title = re.search(r"<h1[^>]*>(.*?)</h1>", page, re.S)
    route_label = _text(title.group(1)).replace("Jadwal Kapal ", "") if title else url
    origin_port = _labelled(page, "Pelabuhan Asal")
    destination_port = _labelled(page, "Pelabuhan Tujuan")

    blocks = list(_BLOCK_RE.finditer(page))
    schedules: list[Schedule] = []
    for i, m in enumerate(blocks):
        uid = m.group(1)
        end = blocks[i + 1].start() if i + 1 < len(blocks) else len(page)
        block = page[m.start():end]
        dep_text = _after(block, "Keberangkatan")
        arr_text = _after(block, "Perkiraan tiba")
        dep = parse_id_datetime(dep_text or "")
        if not dep:
            continue
        arr = parse_id_datetime(arr_text or "")
        ship = re.search(r'id="ship_name"[^>]*>.*?</label>\s*<div>(.*?)</div>', block, re.S)
        classes = []
        free_drivers = {}
        for row in _ROW_RE.finditer(block):
            name_html = row.group("name")
            name = _text(re.split(r"<br\s*/?>", name_html)[0])
            free = _FREE_RE.search(name_html)
            if free:
                free_drivers[name] = int(free.group(1))
            status = _text(row.group("status"))
            price_digits = re.sub(r"[^\d]", "", _text(row.group("price")))
            classes.append(
                TicketClass(
                    name=name,
                    status=status,
                    available=_is_available(status),
                    price=int(price_digits) if price_digits else None,
                )
            )
        match = apply_matching(classes, query, free_drivers)
        schedules.append(
            Schedule(
                id=f"alp:{uid}",
                provider="alp",
                route=route_label,
                origin_port=origin_port,
                destination_port=destination_port,
                ship=_text(ship.group(1)) if ship else None,
                departure=iso(dep),
                departure_text=dep_text,
                arrival=iso(arr) if arr else None,
                arrival_text=arr_text,
                booking_url=f"{BASE}/ticket?action=add&schedule_uid={uid}",
                classes=classes,
                match_available=match,
            )
        )
    return route_label, schedules


def _is_available(status: str) -> bool:
    low = status.lower()
    return "tersedia" in low and "tidak" not in low and "belum" not in low


def _labelled(page: str, label: str) -> str | None:
    m = re.search(re.escape(label) + r"\s*</[^>]+>\s*(.*?)</div>", page, re.S)
    return _text(m.group(1)) or None if m else None


def _after(block: str, label: str) -> str | None:
    m = re.search(re.escape(label) + r"\s*<span>(.*?)</span>", block, re.S)
    return _text(m.group(1)) if m else None


def apply_matching(classes: list[TicketClass], query: Query, free_drivers: dict[str, int]) -> bool:
    """Mark classes relevant to the query; return True if the whole party can book."""
    pax = query.passengers
    needs: list[list[TicketClass]] = []
    adults_needing_tickets = pax.adult
    if query.vehicle_class:
        vehicle = [c for c in classes if vehicle_matches(query.vehicle_class, c.name)]
        needs.append(vehicle)
        if vehicle:
            adults_needing_tickets = max(0, pax.adult - min(free_drivers.get(c.name, 0) for c in vehicle))
    for kind, count in (("adult", adults_needing_tickets), ("child", pax.child), ("infant", pax.infant)):
        if count > 0:
            needs.append([c for c in classes if passenger_matches(kind, c.name, query.passenger_class)])
    for group in needs:
        for c in group:
            c.matches = True
    return bool(needs) and all(any(c.available for c in group) for group in needs)


class AlpProvider(Provider):
    key = "alp"
    name = "ALP (alp.co.id)"
    url = BASE + "/"

    def fetch_schedules(self):
        session = self.session or new_session(self.config.timeout)
        settings = self.config.alp
        if settings.route:
            path = settings.route
            if path.startswith("http"):
                path = "/" + path.split("://", 1)[1].split("/", 1)[1]
            elif not path.startswith("/"):
                path = f"/lintasan/{path}"
        else:
            pages = []
            for p in ("/lintasan", "/"):
                r = session.get(BASE + p)
                check(r, f"ALP {p}")
                pages.append(r.text)
            path = pick_route(find_routes(*pages), settings.origin, settings.destination).path
        self.url = BASE + path
        r = session.get(self.url)
        check(r, f"ALP {path}")
        route, schedules = parse_route_page(r.text, self.config.query, self.url)
        return route, [s for s in schedules if self.in_window(datetime.fromisoformat(s.departure))]

