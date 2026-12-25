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


def sched(sid, dep, available=True, provider="alp", quota=None, price=100, trip=None):
    status = "Tersedia" if available else "Habis"
    return Schedule(id=sid, provider=provider, route="A ke B", departure=dep, departure_text=dep[:16],
                    ship="KM X", classes=[TicketClass("Gol IV A", status, available, price, quota, True)],
                    match_available=available, trip=trip)


def result(key, schedules, ok=True):
    return ProviderResult(key=key, name=key.upper(), url="u", fetched_at="2026-12-25T08:00:00+07:00", status="ok" if ok else "error",
                          error=None if ok else "boom", route="A ke B", schedules=copy.deepcopy(schedules))


def run(cfg, store, results):
    """Fill what a real provider sets: each schedule's trip and the trips fetched successfully."""
    for r in results:
        pairs = cfg.provider_routes(r.key)
        for sc in r.schedules:
            sc.trip = sc.trip or pairs[0][0].id
        if r.ok and not r.ok_trips:
            r.ok_trips = {t.id for t, _ in pairs}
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


def test_one_notification_per_changed_trip(tmp_path, make_config):
    store = DataStore(tmp_path)
    cfg = make_config(TRIPS="Banyuwangi > Bali; Bali > Lombok", PROVIDERS="ferizy")
    a = sched("f:1", "2026-12-26T10:00:00+07:00", provider="ferizy", trip="banyuwangi-bali")
    b = sched("f:2", "2026-12-26T12:00:00+08:00", provider="ferizy", trip="bali-lombok")
    out, n = run(cfg, store, [result("ferizy", [a, b])])
    assert sorted(t for t, _ in n.sent) == ["🎫 Tickets available: Bali → Lombok",
                                           "🎫 Tickets available: Banyuwangi → Bali"]
    assert [t["id"] for t in out.snapshot["trips"]] == ["banyuwangi-bali", "bali-lombok"]
    changes = (tmp_path / "changes.json").read_text()
    assert '"trip": "bali-lombok"' in changes and "Banyuwangi → Bali: FERIZY 1 new" in changes

    b2 = sched("f:2", "2026-12-26T12:00:00+08:00", provider="ferizy", trip="bali-lombok", available=False)
    out, n = run(cfg, store, [result("ferizy", [a, b2])])
    assert [t for t, _ in n.sent] == ["⛴️ Schedule changed: Bali → Lombok"]


def test_dropping_a_trip_is_not_a_removal(tmp_path, make_config):
    store = DataStore(tmp_path)
    a = sched("f:1", "2026-12-26T10:00:00+07:00", provider="ferizy", trip="banyuwangi-bali")
    b = sched("f:2", "2026-12-26T12:00:00+08:00", provider="ferizy", trip="bali-lombok")
    run(make_config(TRIPS="Banyuwangi > Bali; Bali > Lombok", PROVIDERS="ferizy"), store, [result("ferizy", [a, b])])
    out, n = run(make_config(TRIPS="Bali > Lombok", PROVIDERS="ferizy"), store, [result("ferizy", [b])])
    assert out.diff.empty and n.sent == []
    assert [s["id"] for s in out.snapshot["schedules"]] == ["f:2"]


def test_one_failing_trip_does_not_affect_the_other(tmp_path, make_config):
    store = DataStore(tmp_path)
    cfg = make_config(TRIPS="Banyuwangi > Bali; Bali > Lombok", PROVIDERS="ferizy")
    a = sched("f:1", "2026-12-26T10:00:00+07:00", provider="ferizy", trip="banyuwangi-bali")
    b = sched("f:2", "2026-12-26T12:00:00+08:00", provider="ferizy", trip="bali-lombok")
    run(cfg, store, [result("ferizy", [a, b])])

    partial = result("ferizy", [sched("f:2", "2026-12-26T12:00:00+08:00", provider="ferizy",
                                      trip="bali-lombok", available=False)])
    partial.ok_trips = {"bali-lombok"}
    partial.trip_errors = {"banyuwangi-bali": "Tanjung Wangi → Celukan Bawang: no IVA"}
    out, n = run(cfg, store, [partial])
    assert [t for t, _ in n.sent] == ["⛴️ Schedule changed: Bali → Lombok"]  # no false "removed" for the other
    by_id = {s["id"]: s for s in out.snapshot["schedules"]}
    assert by_id["f:1"]["stale"] is True and by_id["f:2"]["stale"] is False
    trips = {t["id"]: t for t in out.snapshot["trips"]}
    assert trips["banyuwangi-bali"]["errors"] == {"ferizy": "Tanjung Wangi → Celukan Bawang: no IVA"}
    assert trips["bali-lombok"]["errors"] == {}


def test_class_not_offered_is_a_note_not_an_error(tmp_path, make_config):
    store = DataStore(tmp_path)
    cfg = make_config(TRIPS="Banyuwangi > Bali; Bali > Lombok", PROVIDERS="ferizy")
    noted = result("ferizy", [sched("f:2", "2026-12-26T12:00:00+08:00", provider="ferizy", trip="bali-lombok")])
    noted.ok_trips = {"bali-lombok", "banyuwangi-bali"}
    noted.trip_notes = {"banyuwangi-bali": "Tanjung Wangi → Celukan Bawang: vehicle class II not offered"}
    out, _ = run(cfg, store, [noted])
    trips = {t["id"]: t for t in out.snapshot["trips"]}
    assert trips["banyuwangi-bali"]["errors"] == {}
    assert trips["banyuwangi-bali"]["notes"] == {"ferizy": "Tanjung Wangi → Celukan Bawang: vehicle class II not offered"}
    assert trips["bali-lombok"]["notes"] == {}
    assert out.snapshot["providers"]["ferizy"]["error"] is None


def test_quota_drop_below_threshold_notifies_once_per_crossing(tmp_path, make_config):
    store = DataStore(tmp_path)
    cfg = make_config(PROVIDERS="ferizy", NOTIFY_QUOTA_BELOW="20")
    dep = "2026-12-26T10:00:00+08:00"
    sent = []
    for quota in (150, 40, 19, 5, 25, 12):
        _, n = run(cfg, store, [result("ferizy", [sched("f:1", dep, provider="ferizy", quota=quota)])])
        sent.append(n.sent[0][1] if n.sent else None)
    assert sent[0] is not None          # first run lists everything
    assert sent[1] is None              # 150 -> 40: quota noise
    assert "kuota 40 → 19 (below 20)" in sent[2]
    assert sent[3] is None              # 19 -> 5: already below
    assert sent[4] is None              # 5 -> 25: back up, not notified
    assert "kuota 25 → 12 (below 20)" in sent[5]


def test_quota_threshold_off_by_default(tmp_path, make_config):
    store = DataStore(tmp_path)
    cfg = make_config(PROVIDERS="ferizy")
    run(cfg, store, [result("ferizy", [sched("f:1", "2026-12-26T10:00:00+08:00", provider="ferizy", quota=30)])])
    out, n = run(cfg, store, [result("ferizy", [sched("f:1", "2026-12-26T10:00:00+08:00", provider="ferizy", quota=2)])])
    assert out.diff.empty and n.sent == []
