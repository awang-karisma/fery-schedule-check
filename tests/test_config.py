import pytest

from ferry_check.config import ConfigError, load_config


def test_defaults_and_overrides():
    cfg = load_config({"ORIGIN": "A", "DESTINATION": "B", "FERIZY_ORIGIN": "Padang Bai",
                       "PASSENGERS_ADULT": "3", "GITHUB_REPOSITORY": "Me/ferry"})
    assert cfg.providers == ("alp", "ferizy")
    assert cfg.query.passengers.adult == 3
    assert cfg.alp.origin == "A" and cfg.ferizy.origin == "Padang Bai"
    assert cfg.window_days == 7
    assert cfg.pages_url == "https://me.github.io/ferry/"
    assert not cfg.pushover.enabled


def test_window_is_seven_days_from_today(make_config):
    start, end = make_config().window
    assert (start.isoformat(), end.isoformat()) == ("2026-12-25", "2026-12-31")


@pytest.mark.parametrize("env", [
    {"PROVIDERS": "alp,nope", "ORIGIN": "a", "DESTINATION": "b"},
    {"PROVIDERS": "alp"},
    {"ORIGIN": "a", "DESTINATION": "b", "PASSENGERS_ADULT": "x"},
    {"ORIGIN": "a", "DESTINATION": "b", "PASSENGERS_ADULT": "0"},
])
def test_invalid(env):
    with pytest.raises(ConfigError):
        load_config(env)


def test_pushover_enabled_by_webhook_or_token():
    base = {"ORIGIN": "a", "DESTINATION": "b"}
    assert load_config({**base, "PUSHOVER_WEBHOOK_URL": "https://x"}).pushover.enabled
    assert load_config({**base, "PUSHOVER_TOKEN": "t", "PUSHOVER_USER": "u"}).pushover.enabled
    assert not load_config({**base, "PUSHOVER_TOKEN": "t"}).pushover.enabled
