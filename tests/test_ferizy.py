import hashlib
import hmac

import pytest

from ferry_check.config import Passengers, Query
from ferry_check.providers import ferizy as fz
from ferry_check.providers.base import NotOffered, ProviderError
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


def test_build_services_vehicle():
    q = Query(Passengers(adult=2, child=1), vehicle_class="IVA")
    passengers, vehicle_id, label = fz.build_services(FakeApi().service_types("26"), q)
    # this route has no ANAK service: the child is booked as an adult
    assert passengers == [{"serviceId": "7", "capacity": 3}]
    assert vehicle_id == "14" and label == "Golongan IV - Penumpang"
    types = FakeApi().service_types("26")
    for group in types:
        group["detail"] = [d for d in group["detail"] if d.get("serviceCode") != "GOL IX"]
    with pytest.raises(NotOffered, match="vehicle class IX not offered"):
        fz.build_services(types, Query(Passengers(), vehicle_class="IX"))


def test_parse_ship_schedule():
    classes, ok = fz.parse_ship_schedule(fixture_json("ferizy", "ship_vehicle.json"), "x")
    assert ok and [c.quota for c in classes] == [29, 283]
    classes, ok = fz.parse_ship_schedule({"status": False, "message": "Kuota habis"}, "Golongan IV")
    assert not ok and classes[0].status == "Kuota habis" and classes[0].matches


def test_provider_window(monkeypatch, make_config):
    api = FakeApi()
    monkeypatch.setattr(fz, "FerizyApi", lambda *a, **k: api)
    cfg = make_config(PROVIDERS="ferizy", ORIGIN="Padang Bai", DESTINATION="Lembar")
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
        def service_types(self, route_id):
            raise RuntimeError("HTTP 500 blocked")
    monkeypatch.setattr(fz, "FerizyApi", lambda *a, **k: Broken())
    result = fz.FerizyProvider(make_config(PROVIDERS="ferizy", ORIGIN="Padang Bai", DESTINATION="Lembar")).run()
    assert result.status == "error" and "blocked" in result.error


def test_route_without_schedule_is_empty_not_error(monkeypatch, make_config):
    class NoSlots(FakeApi):
        def check_in_slots(self, route_id):
            return []

        def service_types(self, route_id):
            raise AssertionError("not needed without slots")
    monkeypatch.setattr(fz, "FerizyApi", lambda *a, **k: NoSlots())
    result = fz.FerizyProvider(make_config(PROVIDERS="ferizy", ORIGIN="Padang Bai", DESTINATION="Lembar")).run()
    assert result.ok and result.schedules == []


def test_check_in_404_means_no_slots():
    from ferry_check.providers.ferizy_api import FerizyApi

    api = FerizyApi.__new__(FerizyApi)
    api.call = lambda *a, **k: {"responseCode": "404", "responseMessage": "Data not found"}
    assert api.check_in_slots("601603") == []


def test_route_errors_are_per_trip(monkeypatch, make_config):
    class OneBad(FakeApi):
        def check_in_slots(self, route_id):
            if route_id != "26":
                raise RuntimeError("boom")
            return super().check_in_slots(route_id)
    monkeypatch.setattr(fz, "FerizyApi", lambda *a, **k: OneBad())
    cfg = make_config(PROVIDERS="ferizy", TRIPS="Banyuwangi > Bali; Bali > Lombok")
    result = fz.FerizyProvider(cfg).run()
    assert result.ok and result.ok_trips == {"bali-lombok"}
    assert list(result.trip_errors) == ["banyuwangi-bali"] and "boom" in result.error
    assert result.schedules and {s.trip for s in result.schedules} == {"bali-lombok"}


class _Resp:
    def __init__(self, status, data):
        self.status_code, self._data, self.text = status, data, str(data)

    def json(self):
        return self._data


def test_rejected_token_signs_in_again(monkeypatch):
    """The public client's shared token is replaced server-side; a 401 means sign in again."""
    from ferry_check.providers import ferizy_api as fa

    class Session:
        def __init__(self):
            self.tokens = []

        def request(self, method, url, headers=None, data=None):
            self.tokens.append(headers["Authorization"])
            if headers["Authorization"] == "Bearer old":
                return _Resp(401, {"error": "Unauthorized", "message": "The Token has expired on 2026-12-25T09:24:46Z."})
            return _Resp(200, {"originHarbour": {"data": [{"harbourId": "1"}]}})

    api = fa.FerizyApi(session=Session())
    logins = iter(["old", "new"])

    def authenticate():
        api._token, api._secret = next(logins), "secret"

    monkeypatch.setattr(api, "authenticate", authenticate)
    assert api.origins() == [{"harbourId": "1"}]
    assert api.session.tokens == ["Bearer old", "Bearer new"]
    assert api.origins() == [{"harbourId": "1"}]  # the new token is kept
    assert api.session.tokens[-1] == "Bearer new"


def test_second_401_is_an_error(monkeypatch):
    from ferry_check.http import HttpError
    from ferry_check.providers import ferizy_api as fa

    class Session:
        def request(self, method, url, headers=None, data=None):
            return _Resp(401, {"responseCode": "401", "responseMessage": "Invalid Token"})

    api = fa.FerizyApi(session=Session())
    monkeypatch.setattr(api, "authenticate", lambda: setattr(api, "_token", "t") or setattr(api, "_secret", "s"))
    with pytest.raises(HttpError, match="HTTP 401"):
        api.origins()
