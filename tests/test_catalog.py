import pytest

from ferry_check.catalog import UnknownLocation, find_routes, load_routes, locations, resolve_location, routes_table
from ferry_check.catalog.locations import GROUPS


def test_every_grouped_stop_exists_in_routes():
    stops = {(p, s) for p, routes in load_routes().items() for r in routes for s in (r.origin, r.destination)}
    missing = [(loc, p, s) for loc, g in GROUPS.items() for p, ss in g.items() for s in ss if (p, s) not in stops]
    assert missing == []


def test_location_groups_both_providers():
    routes = find_routes("banyuwangi", "LOMBOK")
    assert [r.slug for r in routes["alp"]] == ["banyuwangi-ke-lombok"]
    assert {r.label for r in routes["ferizy"]} == {"Tanjung Wangi → Peltra Lembar"}


def test_port_name_selects_only_that_port():
    loc, stops = resolve_location("Padang Bai")
    assert loc == "Bali" and stops == {"ferizy": {"Padang Bai"}}
    routes = find_routes("Padang Bai", "Lombok")
    assert routes["alp"] == [] and [r.route_id for r in routes["ferizy"]] == ["26"]


def test_ungrouped_stop_is_its_own_location():
    assert "Kupang" in locations()
    assert find_routes("Kupang", "Rote")["ferizy"]


def test_unknown_location():
    with pytest.raises(UnknownLocation):
        resolve_location("Atlantis")


def test_routes_table_covers_every_route():
    table = routes_table()
    assert ("Banyuwangi", "Lombok", "✓", "Tanjung Wangi → Peltra Lembar") in table
    assert sum(len(f.split(", ")) for *_, f in table if f) == len(load_routes()["ferizy"])
