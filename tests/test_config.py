import pytest

from ferry_check.config import ConfigError, load_config


def test_defaults_and_routes():
    cfg = load_config({"ORIGIN": "Banyuwangi", "DESTINATION": "Lombok",
                       "PASSENGERS_ADULT": "3", "GITHUB_REPOSITORY": "Me/ferry"})
    assert cfg.providers == ("alp", "ferizy")
    assert [r.slug for r in cfg.routes["alp"]] == ["banyuwangi-ke-lombok"]
    assert [r.label for r in cfg.routes["ferizy"]] == ["Tanjung Wangi → Peltra Lembar"]
    assert cfg.query.passengers.adult == 3
    assert cfg.window_days == 7
    assert cfg.pages_url == "https://me.github.io/ferry/"
    assert not cfg.notify.enabled


def test_window_is_seven_days_from_today(make_config):
    start, end = make_config().window
    assert (start.isoformat(), end.isoformat()) == ("2026-12-25", "2026-12-31")


@pytest.mark.parametrize("env", [
    {"PROVIDERS": "alp,nope", "ORIGIN": "Bali", "DESTINATION": "Lombok"},
    {"PROVIDERS": "alp"},
    {"ORIGIN": "Atlantis", "DESTINATION": "Lombok"},
    {"ORIGIN": "Bali", "DESTINATION": "Lombok", "PROVIDERS": "alp"},  # ALP does not sell it
    {"ORIGIN": "Bali", "DESTINATION": "Lombok", "PASSENGERS_ADULT": "x"},
    {"ORIGIN": "Bali", "DESTINATION": "Lombok", "PASSENGERS_ADULT": "0"},
    {"ORIGIN": "Bali", "DESTINATION": "Lombok", "VEHICLE_CLASS": "IV"},
])
def test_invalid(env):
    with pytest.raises(ConfigError):
        load_config(env)


def test_notify_auto_uses_configured_channels():
    base = {"ORIGIN": "Bali", "DESTINATION": "Lombok"}
    assert load_config(base).notify.types == ()
    assert load_config({**base, "PUSHOVER_WEBHOOK_URL": "https://x"}).notify.types == ("pushover",)
    assert load_config({**base, "PUSHOVER_TOKEN": "t", "PUSHOVER_USER": "u",
                        "DISCORD_WEBHOOK_URL": "https://d"}).notify.types == ("pushover", "discord")
    assert load_config({**base, "PUSHOVER_TOKEN": "t"}).notify.types == ()


def test_notify_type_explicit():
    base = {"ORIGIN": "Bali", "DESTINATION": "Lombok", "DISCORD_WEBHOOK_URL": "https://d", "WEBHOOK_URL": "https://w",
            "WEBHOOK_HEADERS": '{"Authorization": "Bearer x"}'}
    cfg = load_config({**base, "NOTIFY_TYPE": "webhook"})
    assert cfg.notify.types == ("webhook",) and cfg.notify.webhook_headers == {"Authorization": "Bearer x"}
    assert load_config({**base, "NOTIFY_TYPE": "none"}).notify.types == ()
    with pytest.raises(ConfigError, match="slack needs SLACK_WEBHOOK_URL"):
        load_config({**base, "NOTIFY_TYPE": "discord,slack"})
    with pytest.raises(ConfigError, match="Unknown NOTIFY_TYPE telegram"):
        load_config({**base, "NOTIFY_TYPE": "telegram"})
    with pytest.raises(ConfigError, match="WEBHOOK_HEADERS"):
        load_config({**base, "WEBHOOK_HEADERS": "nope"})
