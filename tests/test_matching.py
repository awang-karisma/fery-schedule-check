import pytest

from ferry_check.matching import parse_vehicle_class, passenger_kind, vehicle_key, vehicle_matches


@pytest.mark.parametrize("text,key", [
    ("IV A", ("IV", "A")), ("4a", ("IV", "A")), ("Gol IV A: Sedan, Jeep", ("IV", "A")),
    ("Golongan IV - Penumpang", ("IV", "A")), ("GOL IV B", ("IV", "B")), ("Golongan II ", ("II", "")),
    ("Gol III: Sepeda Motor Roda 3", ("III", "")), ("Golongan IX", ("IX", "")), ("", None),
    ("GOLONGAN IVA", ("IV", "A")), ("GOLONGAN VIB", ("VI", "B")), ("GOLONGAN VIII", ("VIII", "")),
    ("Ivan", None),
])
def test_vehicle_key(text, key):
    assert vehicle_key(text) == key


def test_vehicle_matches():
    assert vehicle_matches("IVA", "Gol IV A: Sedan, Jeep dan sejenisnya")
    assert vehicle_matches("IVA", "GOL IV A")
    assert vehicle_matches("IVA", "Golongan IV - Penumpang")
    assert vehicle_matches("IVB", "Golongan IV - Barang")
    assert not vehicle_matches("IVA", "Gol IV B: Kendaraan Kecil Barang")
    assert not vehicle_matches("II", "Penumpang Dewasa Eco")
    assert not vehicle_matches("I", "Gol II: Sepeda Motor")
    assert vehicle_matches("VII", "GOL VII") and not vehicle_matches("VI" + "I", "GOL VIII")


@pytest.mark.parametrize("value,code", [
    ("IVA", "IVA"), ("iv a", "IVA"), ("IV-B", "IVB"), ("Gol VI A", "VIA"), ("viii", "VIII"), ("", ""),
])
def test_parse_vehicle_class(value, code):
    assert parse_vehicle_class(value) == code


@pytest.mark.parametrize("value", ["IV", "4A", "X", "IIA", "car"])
def test_parse_vehicle_class_rejects(value):
    with pytest.raises(ValueError, match="Use one of"):
        parse_vehicle_class(value)


def test_passenger_kind():
    assert passenger_kind("Penumpang Dewasa Eco") == "adult"
    assert passenger_kind("Bayi Ekonomi") == "infant"
    assert passenger_kind("Gol II: Sepeda Motor") is None
