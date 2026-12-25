import hashlib
import hmac

import pytest

from ferry_check.config import Passengers, Query
from ferry_check.providers import ferizy as fz
from ferry_check.providers.base import ProviderError
from ferry_check.providers.ferizy_api import aes_decrypt, aes_encrypt, sign

from conftest import fixture_json


class FakeApi:
    def __init__(self, *a, **k):
        self.bodies = []

    def origins(self):
        return fixture_json("ferizy", "origin.json")["originHarbour"]["data"]

    def destinations(self, origin_id):
        assert origin_id == "196"
        return fixture_json("ferizy", "destination.json")["destinationHarbour"]["data"]

    def service_types(self, route_id):
        return fixture_json("ferizy", "service_type.json")["jenisPenggunaJasa"]["data"]

    def check_in_slots(self, route_id):
        return fixture_json("ferizy", "check_in.json")["jadwalMasukPelabuhan"]["data"]

    def ship_schedule(self, body):
        self.bodies.append(body)
        name = "ship_vehicle.json" if body["services"]["vehicleId"] else "ship_passenger.json"
        return fixture_json("ferizy", name)


def test_aes_roundtrip_and_signature():
    assert aes_decrypt(aes_encrypt("asdp@ticket-prod.com|2026-12-25T10:00:00+07:00")).startswith("asdp@")
    expected = hmac.new(b"secret", b"GET:/p:tok:" + hashlib.sha256(b"").hexdigest().encode() + b":ts",
                        hashlib.sha512).hexdigest()
    assert sign("GET", "/p", "tok", "", "ts", "secret") == expected


def test_resolve_route():
    r = fz.resolve_route(FakeApi(), "padang bai", "lembar")
    assert (r.route_id, r.origin, r.destination) == ("26", "Padang Bai", "Lembar")
    with pytest.raises(ProviderError, match="Available"):
        fz.resolve_route(FakeApi(), "Merak", "Bakauheni")


def test_build_services_vehicle():
    q = Query("a", "b", Passengers(adult=2, child=1), vehicle_class="IV A")
    passengers, vehicle_id, label = fz.build_services(FakeApi().service_types("26"), q)
    # this route has no ANAK service: the child is booked as an adult
    assert passengers == [{"serviceId": "7", "capacity": 3}]
    assert vehicle_id == "14" and label == "Golongan IV - Penumpang"
    with pytest.raises(ProviderError, match="not on this Ferizy route"):
        fz.build_services(FakeApi().service_types("26"), Query("a", "b", Passengers(), vehicle_class="X"))


def test_parse_ship_schedule():
    classes, ok = fz.parse_ship_schedule(fixture_json("ferizy", "ship_vehicle.json"), "x")
    assert ok and [c.quota for c in classes] == [29, 283]
    classes, ok = fz.parse_ship_schedule({"status": False, "message": "Kuota habis"}, "Golongan IV")
    assert not ok and classes[0].status == "Kuota habis" and classes[0].matches


def test_provider_window(monkeypatch, make_config):
    api = FakeApi()
    monkeypatch.setattr(fz, "FerizyApi", lambda *a, **k: api)
    cfg = make_config(PROVIDERS="ferizy")
    result = fz.FerizyProvider(cfg).run()
    assert result.ok, result.error
    deps = [s.departure for s in result.schedules]
    assert deps and deps == sorted(deps)
    # 08:00 WIB = 09:00 WITA: earlier slots of today are skipped; window ends 31 Dec
    assert deps[0] >= "2026-12-25T09:00:00+08:00" and all(d < "2027-01-01" for d in deps)
    assert result.schedules[0].id.startswith("ferizy:26:")
    assert api.bodies[0]["services"]["vehicleId"] == "14"
    assert api.bodies[0]["departure"]["time"].endswith(":00")


def test_provider_error_is_reported(monkeypatch, make_config):
    class Broken(FakeApi):
        def origins(self):
            raise RuntimeError("HTTP 500 blocked")
    monkeypatch.setattr(fz, "FerizyApi", lambda *a, **k: Broken())
    result = fz.FerizyProvider(make_config(PROVIDERS="ferizy")).run()
    assert result.status == "error" and "blocked" in result.error
