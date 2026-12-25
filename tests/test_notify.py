import json
from pathlib import Path

import pytest

from ferry_check.config import NotifySettings
from ferry_check.diff import Change, Diff
from ferry_check.models import Schedule, TicketClass
from ferry_check.notify import Dispatcher, Notification, NotifyError, TemplateError, build_dispatcher, build_notification
from ferry_check.notify.adapters import DiscordNotifier, PushoverNotifier, SlackNotifier, WebhookNotifier
from ferry_check.notify.templates import load_template, render

TEMPLATES = Path(__file__).resolve().parents[1] / "templates" / "notify"


def tpl(name):
    return load_template(TEMPLATES, name)


def sched(sid, ok=True, provider="alp"):
    return Schedule(id=sid, provider=provider, route="r", departure="2026-12-26T10:00:00+07:00",
                    departure_text="26 Des 2026 10:00 WIB", ship="KM X",
                    classes=[TicketClass("Gol IV A", "Tersedia", ok, 1, None, True)], match_available=ok)


def capture(notifier):
    calls = []
    notifier._post = lambda url, body, headers: calls.append((url, body, headers))
    return calls


NOTE = Notification("Title", ["a", "b"], url="https://p", important=True, event={"summary": "s"}, route="A → B")


def test_render_rules():
    v = {"a": "x", "n": 3, "empty": "", "obj": {"k": 1}, "flag": False}
    assert render({"s": "{{a}}-{{n}}", "n": "{{n}}", "o": "{{obj}}", "f": "{{flag}}", "gone": "{{empty}}",
                   "list": ["{{empty}}", "{{a}}"]}, v) == {"s": "x-3", "n": 3, "o": {"k": 1}, "f": False, "list": ["x"]}
    with pytest.raises(TemplateError, match="Unknown placeholder"):
        render({"x": "{{nope}}"}, v)


def test_build_notification_uses_message_template():
    diff = Diff(added=[sched("a")], changed=[Change(sched("b", ok=False), ["Gol IV A: Tersedia → Habis"])],
                removed=[sched("c", provider="ferizy")])
    n = build_notification(diff, "Banyuwangi ke Lombok", tpl("message"), "https://p", {"summary": "x"})
    assert n.important and n.title == "🎫 Tickets available: Banyuwangi ke Lombok"
    assert n.lines == ["➕ ✅ ALP 26 Des 2026 10:00 WIB KM X",
                       "✏️ ❌ ALP 26 Des 2026 10:00 WIB KM X: Gol IV A: Tersedia → Habis",
                       "➖ Ferizy 26 Des 2026 10:00 WIB KM X"]
    custom = {**tpl("message"), "title_changed": "Ferry {{route}}!", "line_removed": "gone: {{departure}}"}
    n = build_notification(Diff(removed=[sched("c")]), "r", custom)
    assert not n.important and n.title == "Ferry r!" and n.lines == ["gone: 26 Des 2026 10:00 WIB"]


def test_text_truncates_with_tail():
    n = Notification("t", [f"line {i:03d} " + "x" * 40 for i in range(100)], more="… and {{count}} more")
    text = n.text(1024)
    assert len(text) <= 1024 and text.endswith("more")


def test_discord_template():
    d = DiscordNotifier(tpl("discord"), "https://discord/hook"); calls = capture(d); d.send(NOTE)
    body = json.loads(calls[0][1])
    assert body["content"] == "Tickets are bookable!"
    assert body["embeds"][0] == {"title": "Title", "description": "a\nb", "url": "https://p", "color": 3046706}
    calls.clear(); d.send(Notification("T", ["a"]))  # not important, no url: key dropped
    assert json.loads(calls[0][1])["embeds"][0] == {"title": "T", "description": "a", "color": 5533306}


def test_slack_webhook_and_pushover_templates():
    s = SlackNotifier(tpl("slack"), "https://slack/hook"); calls = capture(s); s.send(NOTE)
    assert json.loads(calls[0][1]) == {"text": "*Title*\na\nb\n<https://p|Open schedule>"}

    w = WebhookNotifier(tpl("webhook"), "https://w", {"Authorization": "Bearer x"}); calls = capture(w); w.send(NOTE)
    body = json.loads(calls[0][1])
    assert body["event"] == {"summary": "s"} and body["important"] is True and calls[0][2]["Authorization"] == "Bearer x"

    p = PushoverNotifier(tpl("pushover"), token="t", user="u", priority=1); calls = capture(p); p.send(NOTE)
    assert calls[0][0].endswith("messages.json")
    assert b"token=t" in calls[0][1] and b"priority=1" in calls[0][1] and b"url_title=Open+schedule" in calls[0][1]

    pw = PushoverNotifier(tpl("pushover"), webhook_url="https://pushover/webhook"); calls = capture(pw); pw.send(NOTE)
    assert json.loads(calls[0][1]) == {"title": "Title", "message": "a\nb", "url": "https://p",
                                       "url_title": "Open schedule"}


def test_dispatcher_survives_one_failing_channel():
    class Broken(WebhookNotifier):
        def send(self, n):
            raise NotifyError("down")
    ok = WebhookNotifier(tpl("webhook"), "https://ok"); calls = capture(ok)
    d = Dispatcher([Broken(tpl("webhook"), "https://x"), ok], tpl("message"))
    assert d.send(NOTE) and len(calls) == 1 and d.errors == ["webhook: down"]
    assert not Dispatcher([], tpl("message")).send(NOTE)


def test_validate_catches_template_typos(tmp_path):
    for name in ("message", "discord"):
        (tmp_path / f"{name}.json").write_text((TEMPLATES / f"{name}.json").read_text())
    settings = NotifySettings(types=("discord",), discord_webhook_url="https://d")
    build_dispatcher(settings, tmp_path).validate()
    (tmp_path / "discord.json").write_text('{"payload": {"content": "{{titel}}"}}')
    with pytest.raises(TemplateError, match="titel"):
        build_dispatcher(settings, tmp_path).validate()
    with pytest.raises(TemplateError, match="not found"):
        build_dispatcher(NotifySettings(types=("slack",), slack_webhook_url="x"), tmp_path)
