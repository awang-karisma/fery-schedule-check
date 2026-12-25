"""One check run: fetch all providers, diff against stored data, store, notify."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import timedelta

from ferry_check.config import Config
from ferry_check.diff import Diff, diff_schedules
from ferry_check.models import ProviderResult
from ferry_check.notify import Dispatcher, build_dispatcher, build_notification, provider_status_notification
from ferry_check.providers import REGISTRY
from ferry_check.snapshot import build_event, build_snapshot, current_trip_schedules, merge_schedules, ok_scopes, provider_infos
from ferry_check.store import DataStore
from ferry_check.timeutil import iso

log = logging.getLogger(__name__)


@dataclass
class Outcome:
    results: list[ProviderResult]
    diff: Diff
    snapshot: dict
    written: bool
    notified: bool
    status_changes: list[str]
    notify_errors: list[str]


def fetch_all(config: Config) -> list[ProviderResult]:
    results = []
    for key in config.providers:
        provider = REGISTRY[key](config)
        result = provider.run()
        result.url = provider.url
        log.info("%s: %s, %d schedules%s", key, result.status, len(result.schedules),
                 f" ({result.error})" if result.error else "")
        results.append(result)
    return results


def provider_status_changes(old_snapshot: dict | None, results: list[ProviderResult]) -> list[str]:
    old = (old_snapshot or {}).get("providers", {})
    changes = []
    for r in results:
        before = (old.get(r.key) or {}).get("status")
        if before and before != r.status:
            changes.append(f"{r.name}: {before} → {r.status}" + (f" ({r.error})" if r.error else ""))
    return changes


def run_check(config: Config, store: DataStore, notifier: Dispatcher | None = None,
              heartbeat: timedelta | None = None, results: list[ProviderResult] | None = None) -> Outcome:
    if notifier is None:
        notifier = build_dispatcher(config.notify, config.templates_dir, config.timeout)
        notifier.validate()  # fail before fetching if a template is broken
    old_snapshot = store.load_snapshot()
    previous = current_trip_schedules(store.load_schedules(), config)
    results = fetch_all(config) if results is None else results

    scopes = ok_scopes(results)
    schedules = merge_schedules(results, previous, config)
    diff = diff_schedules(previous, schedules, scopes, config.now, config.window, config.notify_quota_below)
    infos = provider_infos(results, old_snapshot, schedules, iso(config.now))
    snapshot = build_snapshot(config, results, schedules, infos)
    status_changes = provider_status_changes(old_snapshot, results)

    written = False
    if not diff.empty or store.needs_write(snapshot, heartbeat):
        store.save_snapshot(snapshot)
        written = True
    store.ensure_files()
    event = build_event(config, diff, results) if not diff.empty else None
    if event:
        store.append_event(event)

    notified = False
    if event:
        # one notification per trip that changed, titled with that trip
        labels = {t.id: t.label for t in config.trips}
        for trip_id, part in diff.by_trip(default=config.trips[0].id).items():
            trip_event = build_event(config, part, results)
            sent = notifier.send(build_notification(part, labels.get(trip_id, trip_id), notifier.texts,
                                                    config.pages_url, trip_event))
            notified = notified or sent
    elif status_changes and config.notify_on_provider_error:
        notified = notifier.send(provider_status_notification(status_changes, notifier.texts, config.pages_url))
    else:
        log.info("No schedule differences; no notification")
    return Outcome(results, diff, snapshot, written, notified, status_changes,
                   list(getattr(notifier, 'errors', [])))
