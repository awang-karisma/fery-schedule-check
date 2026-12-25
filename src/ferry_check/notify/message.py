"""Turn a diff into a channel-neutral Notification, worded by ``templates/notify/message.json``."""

from __future__ import annotations

from ferry_check.diff import Diff
from ferry_check.models import Schedule
from ferry_check.notify.base import Notification
from ferry_check.notify.templates import render_text

PROVIDER_NAMES = {"alp": "ALP", "ferizy": "Ferizy"}


def _vars(s: Schedule, texts: dict, details: list[str] | None = None) -> dict:
    return {
        "mark": texts["mark_available"] if s.match_available else texts["mark_unavailable"],
        "provider": PROVIDER_NAMES.get(s.provider, s.provider),
        "departure": s.departure_text,
        "ship": f" {s.ship}" if s.ship else "",
        "ship_name": s.ship or "",
        "route": s.route,
        "booking_url": s.booking_url or "",
        "details": "; ".join(details or []),
    }


def build_notification(diff: Diff, route: str, texts: dict, url: str = "", event: dict | None = None) -> Notification:
    important = any(s.match_available for s in diff.added) or any(c.schedule.match_available for c in diff.changed)
    title = render_text(texts["title_available" if important else "title_changed"], {"route": route})
    lines = [render_text(texts["line_added"], _vars(s, texts)) for s in diff.added]
    lines += [render_text(texts["line_changed"], _vars(c.schedule, texts, c.details)) for c in diff.changed]
    lines += [render_text(texts["line_removed"], _vars(s, texts)) for s in diff.removed]
    return Notification(title=title, lines=lines, url=url, url_title=texts.get("url_title", "Open schedule"),
                        important=important, event=event, route=route, more=texts.get("more", "…"))


def provider_status_notification(changes: list[str], texts: dict, url: str = "") -> Notification:
    return Notification(title=texts["title_provider_status"], lines=changes, url=url,
                        url_title=texts.get("url_title", "Open schedule"), more=texts.get("more", "…"))
