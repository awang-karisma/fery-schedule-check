"""ferizy.com: the booking site for ASDP's main crossings (Merak, Bakauheni, Ciwandan, Ketapang, Gilimanuk).

It is a different system from trip.ferizy.com (which serves every other port). The site's
own search form talks to a few JSON endpoints protected by a CSRF token that is read from
any page:

- ``GET  /schedule/init`` lists origin ports and vehicle classes
- ``POST /schedule/route`` (``origin``) lists destinations
- ``POST /schedule/ship_class`` (``origin``, ``destination``) lists services (Reguler, Express…)
- ``POST /schedule/timesandkuota`` (``params[...]``) lists hourly check-in slots with quota
- ``GET  /ship_schedule?…`` renders the results page, which embeds an encrypted search
  blob; ``POST /schedule`` with that blob returns the fare and rejects vehicle classes
  the crossing does not carry
"""

from __future__ import annotations

import json
import logging
import re
import time

from ferry_check.http import check, new_session

log = logging.getLogger(__name__)

BASE = "https://ferizy.com/"
_TOKEN_NAME = re.compile(r'name="csrf-token-name"\s+content="([^"]+)"')
_TOKEN = re.compile(r'name="csrf-token"\s+content="([^"]+)"')
_SEARCH_DATA = re.compile(r"window\.searchData\s*=\s*(\{.*?\});")

# timesandkuota / schedule response codes
OK = 1
INVALID_DATE = 130  # "Invalid tanggal keberangkatan": date not open (past, or outside the window)
NOT_AVAILABLE = 131  # "GAGAL. JADWAL TIDAK TERSEDIA": e.g. vehicle class not carried


class FerizyComError(RuntimeError):
    pass


def csrf_from(html: str) -> tuple[str, str]:
    name, token = _TOKEN_NAME.search(html), _TOKEN.search(html)
    if not (name and token):
        raise FerizyComError("ferizy.com page has no CSRF token (site layout changed?)")
    return name[1], token[1]


def search_blob(html: str) -> str | None:
    m = _SEARCH_DATA.search(html)
    return json.loads(m[1]).get("data") if m else None


class FerizyComApi:
    def __init__(self, session=None, timeout: float = 30.0, delay: float = 0.0):
        self.session = session or new_session(timeout)
        self.timeout = timeout
        self.delay = delay
        self._csrf: tuple[str, str] | None = None

    def _wait(self):
        if self.delay:
            time.sleep(self.delay)

    def _headers(self) -> dict:
        return {"X-Requested-With": "XMLHttpRequest", "Referer": BASE}

    def csrf(self) -> tuple[str, str]:
        if self._csrf is None:
            r = self.session.get(BASE, timeout=self.timeout)
            check(r, "ferizy.com /")
            self._csrf = csrf_from(r.text)
        return self._csrf

    def _json(self, r, what: str) -> dict:
        check(r, f"ferizy.com {what}")
        try:
            return r.json()
        except ValueError as exc:
            raise FerizyComError(f"ferizy.com {what}: not JSON ({r.text[:120]!r})") from exc

    def get(self, path: str) -> dict:
        self._wait()
        return self._json(self.session.get(BASE + path, headers=self._headers(), timeout=self.timeout), path)

    def post(self, path: str, data: dict) -> dict:
        name, token = self.csrf()
        self._wait()
        r = self.session.post(BASE + path, data={**data, name: token}, headers=self._headers(), timeout=self.timeout)
        return self._json(r, path)

    def init(self) -> dict:
        return self.get("schedule/init")

    def destinations(self, origin_id: str) -> list[dict]:
        res = self.post("schedule/route", {"origin": origin_id})
        return [d for d in res.get("port_destination") or [] if d.get("id")]

    def ship_classes(self, origin_id: str, destination_id: str) -> list[dict]:
        res = self.post("schedule/ship_class", {"origin": origin_id, "destination": destination_id})
        return [c for c in res.get("data") or [] if c.get("id")]

    def slots(self, params: dict) -> dict:
        """``params``: service_id, origin, destination, depart_date, ship_class[, vehicle_class_id]."""
        return self.post("schedule/timesandkuota", {f"params[{k}]": v for k, v in params.items()})

    def fare(self, query: dict) -> dict:
        """Fare and availability for one slot; ``query`` holds the search form fields."""
        self._wait()
        r = self.session.get(BASE + "ship_schedule", params=query, headers={"Referer": BASE}, timeout=self.timeout)
        check(r, "ferizy.com ship_schedule")
        blob = search_blob(r.text)
        if not blob:
            raise FerizyComError("ferizy.com ship_schedule: no search data on the page (site layout changed?)")
        self._csrf = csrf_from(r.text)
        return self.post("schedule", {"params[data]": blob})
