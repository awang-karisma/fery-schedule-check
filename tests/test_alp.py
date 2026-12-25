from ferry_check.config import Passengers, Query
from ferry_check.providers.alp import find_routes, parse_route_page, pick_route

from conftest import fixture_text

QUERY = Query("Banyuwangi", "Lombok", Passengers(adult=2), vehicle_class="IV A")


def test_route_discovery():
    routes = find_routes(fixture_text("alp", "lintasan.html"), fixture_text("alp", "home.html"))
    slugs = {r.slug for r in routes}
    assert "banyuwangi-ke-lombok" in slugs and "surabaya-ke-makassar" in slugs
    r = pick_route(routes, "Banyuwangi", "Lombok")
    assert r.path == "/lintasan/banyuwangi-ke-lombok-63"
    assert pick_route(routes, "lombok", "banyu").slug == "lombok-ke-banyuwangi"


def test_unknown_route_lists_available():
    import pytest

    from ferry_check.providers import ProviderError
    with pytest.raises(ProviderError, match="Available"):
        pick_route(find_routes(fixture_text("alp", "lintasan.html")), "Jakarta", "Bali")


def test_parse_schedules():
    route, schedules = parse_route_page(fixture_text("alp", "route_with_schedules.html"), QUERY, "u")
    assert route == "Banyuwangi ke Lombok"
    assert len(schedules) == 3
    s = schedules[0]
    assert s.id == "alp:01mabcrshhjs5b4cczzr4389t4"
    assert s.ship == "KM MUTIARA FERINDO II"
    assert s.departure == "2026-12-25T10:00:00+07:00"
    assert s.arrival == "2026-12-25T21:00:00+08:00"
    assert s.origin_port == "Tanjung Wangi" and s.destination_port == "Gili Mas"
    assert s.booking_url.endswith("schedule_uid=01mabcrshhjs5b4cczzr4389t4")
    by_name = {c.name: c for c in s.classes}
    gol4a = by_name["Gol IV A: Sedan, Jeep dan sejenisnya"]
    assert gol4a.price == 1341000 and gol4a.available and gol4a.matches
    # 2 adults ride free with a Gol IV A vehicle, so passenger tickets are not required
    assert not by_name["Penumpang Dewasa Eco"].matches
    assert s.match_available


def test_passenger_only_query_matches_adult_tickets():
    q = Query("a", "b", Passengers(adult=1, infant=1))
    _, schedules = parse_route_page(fixture_text("alp", "route_with_schedules.html"), q, "u")
    matched = {c.name for c in schedules[0].classes if c.matches}
    assert matched == {"Penumpang Dewasa Eco", "Penumpang Bayi Eco"}
    assert schedules[0].match_available


def test_empty_route():
    _, schedules = parse_route_page(fixture_text("alp", "route_empty.html"), QUERY, "u")
    assert schedules == []
