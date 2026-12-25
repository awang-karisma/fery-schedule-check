import json
from datetime import datetime
from pathlib import Path

import pytest

from ferry_check.config import WIB, load_config

FIXTURES = Path(__file__).parent / "fixtures"


def fixture_text(*parts: str) -> str:
    return FIXTURES.joinpath(*parts).read_text(encoding="utf-8")


def fixture_json(*parts: str):
    return json.loads(fixture_text(*parts))


BASE_ENV = {
    "ORIGIN": "Banyuwangi",
    "DESTINATION": "Lombok",
    "FERIZY_ORIGIN": "Padang Bai",
    "FERIZY_DESTINATION": "Lembar",
    "PASSENGERS_ADULT": "2",
    "VEHICLE_CLASS": "IV A",
}


@pytest.fixture
def make_config():
    def make(now=datetime(2026, 12, 25, 8, 0, tzinfo=WIB), **env):
        cfg = load_config({**BASE_ENV, **env})
        object.__setattr__(cfg, "now", now)
        return cfg

    return make
