"""Build the snapshot and change event written to the data branch."""

from __future__ import annotations

from collections import Counter
from datetime import datetime

from ferry_check.config import Config
from ferry_check.diff import Diff
from ferry_check.models import ProviderResult, Schedule
from ferry_check.timeutil import in_window, iso


def merge_schedules(results: list[ProviderResult], previous: list[Schedule], config: Config) -> list[Schedule]:
    """Fresh schedules from healthy providers; the last known ones (marked stale) for failed ones."""
    merged: list[Schedule] = []
    failed = set()
    for r in results:
        if r.ok:
            merged.extend(r.schedules)
        else:
            failed.add(r.key)
    for s in previous:
        if s.provider not in failed:
            continue
        if in_window(datetime.fromisoformat(s.departure), config.now, config.window):
            s.stale = True
            merged.append(s)
    return sorted(merged, key=lambda s: (s.departure, s.provider, s.id))


def provider_infos(results: list[ProviderResult], old_snapshot: dict | None, schedules: list[Schedule],
                   now: str) -> dict:
    """Provider status plus ``last_success_at`` / ``last_changed_at`` carried across runs.

    ``last_changed_at`` is the last time this provider's scraped data (any field,
    quotas included) differed from what was stored.
    """
    old = (old_snapshot or {}).get("providers", {})
    old_items = (old_snapshot or {}).get("schedules", [])
    infos = {}
    for r in results:
        prev = old.get(r.key) or {}
        info = r.info()
        before = [s for s in old_items if s.get("provider") == r.key]
        after = [s.to_dict() for s in schedules if s.provider == r.key]
        changed = r.ok and (old_snapshot is None or before != after or prev.get("status") != r.status)
        info["last_success_at"] = now if r.ok else prev.get("last_success_at")
        info["last_changed_at"] = now if changed else prev.get("last_changed_at")
        infos[r.key] = info
    return infos


def run_info(config: Config, env: dict | None = None) -> dict:
    import os

    env = os.environ if env is None else env
    server, repo, run_id = env.get("GITHUB_SERVER_URL"), env.get("GITHUB_REPOSITORY"), env.get("GITHUB_RUN_ID")
    return {
        "at": iso(config.now),
        "run_number": env.get("GITHUB_RUN_NUMBER") or None,
        "url": f"{server}/{repo}/actions/runs/{run_id}" if server and repo and run_id else None,
    }


def build_snapshot(config: Config, results: list[ProviderResult], schedules: list[Schedule],
                   providers: dict | None = None, last_run: dict | None = None) -> dict:
    start, end = config.window
    return {
        "generated_at": iso(config.now),
        "last_run": last_run or run_info(config),
        "window": {"from": start.isoformat(), "to": end.isoformat(), "days": config.window_days},
        "query": config.query.as_dict(),
        "providers": providers if providers is not None else {r.key: r.info() for r in results},
        "schedules": [s.to_dict() for s in schedules],
        "pages_note": None,
    }


def _brief(s: Schedule) -> dict:
    return {
        "id": s.id,
        "provider": s.provider,
        "departure": s.departure,
        "departure_text": s.departure_text,
        "ship": s.ship,
        "match_available": s.match_available,
    }


def summarize(diff: Diff, names: dict[str, str]) -> str:
    per: dict[str, Counter] = {}
    for kind, items in (("new", diff.added), ("removed", diff.removed), ("changed", [c.schedule for c in diff.changed])):
        for s in items:
            per.setdefault(s.provider, Counter())[kind] += 1
    parts = []
    for provider, counts in per.items():
        bits = []
        if counts["new"]:
            bits.append(f"{counts['new']} new")
        if counts["removed"]:
            bits.append(f"{counts['removed']} removed")
        if counts["changed"]:
            bits.append(f"{counts['changed']} changed")
        parts.append(f"{names.get(provider, provider).split(' (')[0]}: {', '.join(bits)}")
    return "; ".join(parts)


def build_event(config: Config, diff: Diff, results: list[ProviderResult]) -> dict:
    names = {r.key: r.name for r in results}
    return {
        "at": iso(config.now),
        "summary": summarize(diff, names),
        "added": [_brief(s) for s in diff.added],
        "removed": [_brief(s) for s in diff.removed],
        "changed": [{**_brief(c.schedule), "details": c.details} for c in diff.changed],
    }
