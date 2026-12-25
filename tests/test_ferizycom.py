from datetime import date, datetime

import pytest

from ferry_check.providers import ferizycom as fc
from ferry_check.providers.base import ProviderError
from ferry_check.providers.ferizycom_api import csrf_from, search_blob
from ferry_check.timeutil import ZONES

from conftest import fixture_json, fixture_text


class FakeApi:
    """Replays ferizy.com responses; ``times_vehicle.json`` (27 Dec) is served for every day."""

    def __init__(self, *a, fare="fare_vehicle.json", **k):
        self.fare_file = fare
        self.slot_calls, self.fare_calls = [], []

    def init(self):
        return fixture_json("ferizycom", "init.json")

    def ship_classes(self, origin_id, destination_id):
        assert (origin_id, destination_id) in {("5", "4"), ("4", "5")}
        return [c for c in fixture_json("ferizycom", "ship_class_ketapang.json")["data"] if c["id"]]

    def slots(self, params):
        self.slot_calls.append(params)
        return fixture_json("ferizycom", "times_vehicle.json")

    def fare(self, query):
        self.fare_calls.append(query)
        return fixture_json("ferizycom", self.fare_file)


def run(monkeypatch, make_config, api=None, **env):
    api = api or FakeApi()
    monkeypatch.setattr(fc, "FerizyComApi", lambda *a, **k: api)
    cfg = make_config(**{"TRIPS": "Banyuwangi - Bali", "PROVIDERS": "ferizycom", **env})
    return fc.FerizyComProvider(cfg).run(), api


def test_parse_slots():
    slots = fc.parse_slots(fixture_json("ferizycom", "times_vehicle.json"), date(2026, 12, 27), ZONES["WIB"])
    assert len(slots) == 24
    assert slots[0].dt == datetime(2026, 12, 27, 0, 0, tzinfo=ZONES["WIB"])
    assert (slots[0].start, slots[0].end, slots[0].quota, slots[0].disabled) == ("00:00:00", "01:00:00", 600, False)
    assert fc.parse_slots(fixture_json("ferizycom", "times_invalid_date.json"), date(2026, 12, 24), ZONES["WIB"]) == []
    with pytest.raises(ProviderError, match="Server sibuk"):
        fc.parse_slots({"code": 0, "message": "Server sibuk"}, date(2026, 12, 27), ZONES["WIB"])


def test_parse_fare():
    fare = fc.parse_fare(fixture_json("ferizycom", "fare_vehicle.json"))
    assert (fare.vehicle, fare.vehicle_label, fare.adult) == (171400, "GOLONGAN IVA", 0)
    assert fc.parse_fare(fixture_json("ferizycom", "fare_rejected.json")) is None


def test_vehicle_class_mapping():
    classes = fixture_json("ferizycom", "init.json")["vehicle_class"]
    assert fc.vehicle_class_id(classes, "IVA") == ("9", "GOLONGAN IVA")
    assert fc.vehicle_class_id(classes, "II") == ("7", "GOLONGAN II")
    assert fc.vehicle_class_id(classes, "VIB") == ("14", "GOLONGAN VIB")
    with pytest.raises(ProviderError, match="Available: GOLONGAN I$"):
        fc.vehicle_class_id(classes[:1], "IVA")


def test_page_tokens():
    html = fixture_text("ferizycom", "ship_schedule.html")
    assert csrf_from(html) == ("csrf_ferizy", "TOKEN")
    assert search_blob(html) == "BLOB"


def test_car_slots_over_the_window(monkeypatch, make_config):
    result, api = run(monkeypatch, make_config)
    assert result.ok and result.ok_trips == {"banyuwangi-bali"} and not result.trip_errors
    # 25 Dec from 08:00 (16 slots left) + 6 full days of 24 hourly slots
    assert len(result.schedules) == 16 + 6 * 24
    assert [c["depart_date"] for c in api.slot_calls] == [f"2026-12-{d}" for d in range(25, 32)]
    assert api.slot_calls[0] == {"service_id": "2", "origin": "5", "destination": "4", "ship_class": "1",
                                 "vehicle_class_id": "9", "depart_date": "2026-12-25"}
    first = result.schedules[0]
    assert first.id == "ferizycom:5-4:1:2026-12-25T08:00"
    assert first.departure == "2026-12-25T08:00:00+07:00" and first.ship == "Reguler"
    assert first.route == "Ketapang → Gilimanuk" and first.match_available and first.trip == "banyuwangi-bali"
    car, adult = first.classes
    assert (car.name, car.price, car.quota, car.status) == ("GOLONGAN IVA", 171400, 596, "Kuota 596")
    assert (adult.name, adult.price, adult.quota) == ("Dewasa", 0, 596)
    # one fare check per service, with the party from the config
    [q] = api.fare_calls
    assert (q["vehicle_class"], q["adult"], q["depart_date"], q["depart_time"]) == ("9", "2", "2026-12-25",
                                                                                  "08:00:00-09:00:00-596")


def test_foot_passengers(monkeypatch, make_config):
    result, api = run(monkeypatch, make_config, VEHICLE_CLASS="")
    assert "vehicle_class_id" not in api.slot_calls[0] and api.slot_calls[0]["service_id"] == "1"
    assert api.fare_calls[0]["vehicle_class"] == "0"
    assert [c.name for c in result.schedules[0].classes] == ["Pejalan Kaki"]


def test_class_not_carried_is_a_trip_note(monkeypatch, make_config):
    result, api = run(monkeypatch, make_config, api=FakeApi(fare="fare_rejected.json"), VEHICLE_CLASS="VB")
    assert result.status == "ok" and result.error is None and result.schedules == []
    assert result.trip_errors == {} and "banyuwangi-bali" in result.ok_trips
    assert result.trip_notes["banyuwangi-bali"] == ("Ketapang → Gilimanuk: GOLONGAN VB not offered "
                                                    "(Reguler: JADWAL TIDAK TERSEDIA)")
    assert len(api.fare_calls) == fc.FARE_PROBES


def test_days_after_the_booking_window_are_not_asked(monkeypatch, make_config):
    api = FakeApi()
    init = api.init()
    init["config"]["max_booking_date"] = "2026-12-27 16:02:22"
    api.init = lambda: init
    result, _ = run(monkeypatch, make_config, api=api)
    assert [c["depart_date"] for c in api.slot_calls] == ["2026-12-25", "2026-12-26", "2026-12-27"]


def test_trip_uses_ferizycom_for_ketapang(make_config):
    cfg = make_config(TRIPS="Banyuwangi - Bali; Merak - Bakauheni")
    routes = {(t.label, p): [r.label for r in rs] for t in cfg.trips for p, rs in t.routes.items()}
    assert routes[("Banyuwangi → Bali", "ferizycom")] == ["Ketapang → Gilimanuk"]
    assert routes[("Banyuwangi → Bali", "ferizy")] == ["Tanjung Wangi → Celukan Bawang"]
    assert routes[("Merak → Bakauheni", "ferizycom")] == ["Merak → Bakauheni"]
    assert cfg.providers == ("ferizy", "ferizycom")
