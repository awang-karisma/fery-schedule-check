"""Notifications: build channels from configuration and fan out to all of them."""

from __future__ import annotations

import logging
from pathlib import Path

from ferry_check.notify.adapters import (
    REGISTRY,
    DiscordNotifier,
    PushoverNotifier,
    SlackNotifier,
    WebhookNotifier,
)
from ferry_check.notify.base import Notification, Notifier, NotifyError
from ferry_check.notify.message import build_notification, provider_status_notification
from ferry_check.notify.templates import TemplateError, load_template

log = logging.getLogger(__name__)

DEFAULT_TEMPLATES_DIR = Path("templates/notify")


class Dispatcher:
    """Sends to every channel; one failing channel does not stop the others."""

    def __init__(self, notifiers: list[Notifier], texts: dict):
        self.notifiers = notifiers
        self.texts = texts  # message.json
        self.errors: list[str] = []

    def validate(self) -> None:
        """Render every channel's template with sample data; raise TemplateError on mistakes."""
        sample = Notification(title="Sample", lines=["line"], url="https://example.org", important=True,
                              event={"summary": "s", "at": "2026-01-01T00:00:00+07:00"}, route="A → B")
        for key in ("title_available", "title_changed", "title_provider_status", "line_added",
                    "line_changed", "line_removed", "mark_available", "mark_unavailable"):
            if key not in self.texts:
                raise TemplateError(f"message.json is missing {key!r}")
        for n in self.notifiers:
            for important in (True, False):
                sample.important = important
                n.payload(sample)

    @property
    def enabled(self) -> bool:
        return bool(self.notifiers)

    def send(self, notification: Notification) -> bool:
        """Return True if at least one channel delivered."""
        if not self.notifiers:
            log.info("No notification channel configured; would send: %s\n%s",
                     notification.title, notification.text())
            return False
        delivered = 0
        for n in self.notifiers:
            try:
                n.send(notification)
                delivered += 1
                log.info("Notified via %s: %s", n.type, notification.title)
            except (NotifyError, TemplateError) as exc:
                log.error("Notification via %s failed: %s", n.type, exc)
                self.errors.append(f"{n.type}: {exc}")
        return delivered > 0


def build_dispatcher(settings, templates_dir: Path | str = DEFAULT_TEMPLATES_DIR, timeout: float = 20.0) -> Dispatcher:
    """Create the channels named in ``settings.types`` (``config.NotifySettings``)."""
    tpl = lambda name: load_template(templates_dir, name)  # noqa: E731
    factories = {
        "pushover": lambda: PushoverNotifier(tpl("pushover"), settings.pushover_token, settings.pushover_user,
                                             settings.pushover_webhook_url, settings.pushover_device,
                                             settings.pushover_priority, timeout),
        "discord": lambda: DiscordNotifier(tpl("discord"), settings.discord_webhook_url, timeout=timeout),
        "slack": lambda: SlackNotifier(tpl("slack"), settings.slack_webhook_url, timeout=timeout),
        "webhook": lambda: WebhookNotifier(tpl("webhook"), settings.webhook_url, settings.webhook_headers, timeout),
    }
    return Dispatcher([factories[t]() for t in settings.types], tpl("message"))


__all__ = ["REGISTRY", "DEFAULT_TEMPLATES_DIR", "Dispatcher", "Notification", "Notifier", "NotifyError",
           "TemplateError", "build_dispatcher", "build_notification", "provider_status_notification"]
