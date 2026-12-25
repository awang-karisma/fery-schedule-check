import copy
from pathlib import Path
from datetime import datetime, timedelta

from ferry_check.config import WIB
from ferry_check.notify.templates import load_template
from ferry_check.models import ProviderResult, Schedule, TicketClass
from ferry_check.pipeline import run_check
from ferry_check.store import DataStore


class FakeNotifier:
    enabled = True
    errors: list = []
    texts = load_template(Path(__file__).resolve().parents[1] / "templates" / "notify", "message")

    def __init__(self):
        self.sent = []

    def send(self, notification):
        self.sent.append((notification.title, notification.text()))
        return True


def sched(sid, dep, available=True, provider="alp", quota=None, price=100):
    status = "Tersedia" if available else "Habis"
    return Schedule(id=sid, provider=provider, route="A ke B", departure=dep, departure_text=dep[:16],
                    ship="KM X", classes=[TicketClass("Gol IV A", status, available, price, quota, True)],
                    match_available=available)


def result(key, schedules, ok=True):
    return ProviderResult(key=key, name=key.upper(), url="u", fetched_at="2026-12-25T08:00:00+07:00", status="ok" if ok else "error",
                          error=None if ok else "boom", route="A ke B", schedules=copy.deepcopy(schedules))


def run(cfg, store, results):
    n = FakeNotifier()
    out = run_check(cfg, store, n, results=results)
    return out, n


def test_notifies_only_on_difference(tmp_path, make_config):
    store = DataStore(tmp_path)
    cfg = make_config(PROVIDERS="alp")
    s1 = sched("alp:1", "2026-12-26T10:00:00+07:00")
    out, n = run(cfg, store, [result("alp", [s1])])
    assert len(out.diff.added) == 1 and len(n.sent) == 1  # first run: new departure

    out, n = run(cfg, store, [result("alp", [s1])])
    assert out.diff.empty and n.sent == []
    assert not out.written  # unchanged data: no commit, no Pages deploy

    out, n = run(cfg, store, [result("alp", [sched("alp:1", "2026-12-26T10:00:00+07:00", available=False)])])
    assert out.diff.changed[0].details == ["Gol IV A: Tersedia → Habis"]
    assert len(n.sent) == 1

    changes = (tmp_path / "changes.json").read_text()
    assert "Tersedia → Habis" in changes
    assert len(list((tmp_path / "history").glob("*.jsonl"))) == 1


def test_quota_noise_is_ignored(tmp_path, make_config):
    store = DataStore(tmp_path)
    cfg = make_config(PROVIDERS="ferizy")
    run(cfg, store, [result("ferizy", [sched("f:1", "2026-12-26T10:00:00+08:00", provider="ferizy", quota=30)])])
    out, n = run(cfg, store, [result("ferizy", [sched("f:1", "2026-12-26T10:00:00+08:00", provider="ferizy", quota=12)])])
    assert out.diff.empty and n.sent == []
    # the data itself changed, so it is stored (and the site redeployed), just not notified
    assert out.written
    assert out.snapshot["providers"]["ferizy"]["last_changed_at"] == cfg.now.isoformat(timespec="seconds")


def test_past_and_out_of_window_departures_are_not_removals(tmp_path, make_config):
    store = DataStore(tmp_path)
    run(make_config(PROVIDERS="alp"), store, [result("alp", [sched("alp:1", "2026-12-25T10:00:00+07:00")])])
    later = make_config(PROVIDERS="alp", now=datetime(2026, 12, 25, 12, 0, tzinfo=WIB))
    out, n = run(later, store, [result("alp", [])])
    assert out.diff.empty and n.sent == []


def test_failed_provider_keeps_stale_data_without_notifying(tmp_path, make_config):
    store = DataStore(tmp_path)
    cfg = make_config()
    s1 = sched("alp:1", "2026-12-26T10:00:00+07:00")
    run(cfg, store, [result("alp", [s1]), result("ferizy", [])])
    out, n = run(cfg, store, [result("alp", [], ok=False), result("ferizy", [])])
    assert out.diff.empty and n.sent == []
    snap = out.snapshot
    assert snap["schedules"][0]["stale"] is True
    assert snap["providers"]["alp"]["status"] == "error"
    assert snap["providers"]["alp"]["last_success_at"] == cfg.now.isoformat(timespec="seconds")
    assert "last_run" in snap and snap["last_run"]["at"]


def test_removal_is_a_difference(tmp_path, make_config):
    store = DataStore(tmp_path)
    cfg = make_config(PROVIDERS="alp")
    run(cfg, store, [result("alp", [sched("alp:1", "2026-12-27T10:00:00+07:00")])])
    out, n = run(cfg, store, [result("alp", [])])
    assert [s.id for s in out.diff.removed] == ["alp:1"] and len(n.sent) == 1
