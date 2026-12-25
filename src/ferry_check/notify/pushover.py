"""Pushover delivery: a Pushover webhook URL, or the Messages API (token + user key)."""

from __future__ import annotations

import json
import logging
import urllib.error
import urllib.parse
import urllib.request

from ferry_check.config import PushoverSettings

log = logging.getLogger(__name__)

MESSAGES_API = "https://api.pushover.net/1/messages.json"


class PushoverError(RuntimeError):
    pass


class PushoverNotifier:
    def __init__(self, settings: PushoverSettings, timeout: float = 20.0):
        self.settings = settings
        self.timeout = timeout

    @property
    def enabled(self) -> bool:
        return self.settings.enabled

    def send(self, title: str, message: str, url: str = "", url_title: str = "Open schedule") -> None:
        if not self.enabled:
            log.info("Pushover not configured; would send: %s\n%s", title, message)
            return
        s = self.settings
        if s.webhook_url:
            # Pushover webhooks accept any JSON; map these fields in the webhook settings.
            body = json.dumps({"title": title, "message": message, "url": url, "url_title": url_title}).encode()
            req = urllib.request.Request(s.webhook_url, data=body, headers={"Content-Type": "application/json"})
        else:
            fields = {"token": s.token, "user": s.user, "title": title, "message": message,
                      "priority": str(s.priority)}
            if url:
                fields.update(url=url, url_title=url_title)
            if s.device:
                fields["device"] = s.device
            req = urllib.request.Request(MESSAGES_API, data=urllib.parse.urlencode(fields).encode())
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                if resp.status >= 300:
                    raise PushoverError(f"Pushover HTTP {resp.status}")
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode(errors="replace")[:300]
            raise PushoverError(f"Pushover HTTP {exc.code}: {detail}") from exc
        log.info("Pushover notification sent: %s", title)
