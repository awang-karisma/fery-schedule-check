"""Notifier interface and shared HTTP helpers."""

from __future__ import annotations

import json
import logging
import urllib.error
import urllib.parse
import urllib.request
from abc import ABC, abstractmethod
from dataclasses import dataclass, field

from ferry_check import __version__

log = logging.getLogger(__name__)

USER_AGENT = f"ferry-check/{__version__}"


class NotifyError(RuntimeError):
    pass


@dataclass
class Notification:
    title: str
    lines: list[str]
    url: str = ""
    url_title: str = "Open schedule"
    important: bool = False  # e.g. tickets became bookable
    event: dict | None = field(default=None)  # the change event (changes.json entry)
    route: str = ""
    more: str = "… and {{count}} more"  # tail when the message is cut

    def text(self, limit: int | None = None) -> str:
        """Lines joined, cut at ``limit`` characters with the ``more`` tail."""
        from ferry_check.notify.templates import render_text

        out = ""
        for i, line in enumerate(self.lines):
            candidate = f"{out}\n{line}" if out else line
            if limit and len(candidate) > limit - 40:
                if not out:
                    return line[: limit - 1] + "…"
                return out + "\n" + render_text(self.more, {"count": len(self.lines) - i})
            out = candidate
        return out

    def variables(self, limit: int | None = None) -> dict:
        """Placeholders available to payload templates."""
        event = self.event or {}
        return {
            "title": self.title,
            "message": self.text(limit),
            "url": self.url,
            "url_title": self.url_title,
            "important": self.important,
            "route": self.route,
            "summary": event.get("summary", ""),
            "at": event.get("at", ""),
            "added_count": len(event.get("added", [])),
            "removed_count": len(event.get("removed", [])),
            "changed_count": len(event.get("changed", [])),
            "event": self.event,
        }


class Notifier(ABC):
    """One delivery channel. Subclasses set ``type`` and implement ``send``."""

    type: str

    def __init__(self, template: dict, timeout: float = 20.0):
        self.template = template
        self.timeout = timeout

    def payload(self, n: Notification) -> dict:
        """Render this channel's template (``payload_important`` wins for important news)."""
        from ferry_check.notify.templates import TemplateError, render

        node = self.template.get("payload_important") if n.important else None
        node = node if node is not None else self.template.get("payload")
        if not isinstance(node, dict):
            raise TemplateError(f"{self.type} template needs a \"payload\" object")
        return render(node, n.variables(self.template.get("max_message_length")))

    @abstractmethod
    def send(self, notification: Notification) -> None:
        """Deliver or raise NotifyError."""

    # helpers -------------------------------------------------------------

    def post_json(self, url: str, payload: dict, headers: dict[str, str] | None = None) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode()
        self._post(url, body, {"Content-Type": "application/json", **(headers or {})})

    def post_form(self, url: str, fields: dict[str, str]) -> None:
        self._post(url, urllib.parse.urlencode(fields).encode(),
                   {"Content-Type": "application/x-www-form-urlencoded"})

    def _post(self, url: str, body: bytes, headers: dict[str, str]) -> None:
        req = urllib.request.Request(url, data=body, headers={"User-Agent": USER_AGENT, **headers}, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                if resp.status >= 300:
                    raise NotifyError(f"{self.type}: HTTP {resp.status}")
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode(errors="replace")[:300]
            raise NotifyError(f"{self.type}: HTTP {exc.code}: {detail}") from exc
        except urllib.error.URLError as exc:
            raise NotifyError(f"{self.type}: {exc.reason}") from exc
