import pytest

from ferry_check.matching import passenger_kind, vehicle_key, vehicle_matches


@pytest.mark.parametrize("text,key", [
    ("IV A", ("IV", "A")), ("4a", ("IV", "A")), ("Gol IV A: Sedan, Jeep", ("IV", "A")),
    ("Golongan IV - Penumpang", ("IV", "A")), ("GOL IV B", ("IV", "B")), ("Golongan II ", ("II", "")),
    ("Gol III: Sepeda Motor Roda 3", ("III", "")), ("Golongan IX", ("IX", "")), ("", None),
])
def test_vehicle_key(text, key):
    assert vehicle_key(text) == key


def test_vehicle_matches():
    assert vehicle_matches("IV A", "Gol IV A: Sedan, Jeep dan sejenisnya")
    assert vehicle_matches("Golongan IV Penumpang", "GOL IV A")
    assert not vehicle_matches("IV A", "Gol IV B: Kendaraan Kecil Barang")
    assert vehicle_matches("IV", "Gol IV B: Kendaraan Kecil Barang")
    assert not vehicle_matches("II", "Penumpang Dewasa Eco")
    assert not vehicle_matches("I", "Gol II: Sepeda Motor")


def test_passenger_kind():
    assert passenger_kind("Penumpang Dewasa Eco") == "adult"
    assert passenger_kind("Bayi Ekonomi") == "infant"
    assert passenger_kind("Gol II: Sepeda Motor") is None
