"""Notification channels. Payload shape comes from ``templates/notify/<type>.json``;
the channel adds transport details and secrets (URLs, tokens, headers).

Add a channel by subclassing Notifier, adding a template file and registering it in REGISTRY.
"""

from __future__ import annotations

from ferry_check.notify.base import Notification, Notifier

PUSHOVER_API = "https://api.pushover.net/1/messages.json"


class PushoverNotifier(Notifier):
    """Pushover via the Messages API (token + user key) or a Pushover webhook URL."""

    type = "pushover"

    def __init__(self, template: dict, token: str = "", user: str = "", webhook_url: str = "",
                 device: str = "", priority: int = 0, timeout: float = 20.0):
        super().__init__(template, timeout)
        self.token, self.user, self.webhook_url = token, user, webhook_url
        self.device, self.priority = device, priority

    def send(self, n: Notification) -> None:
        payload = self.payload(n)
        if self.webhook_url:
            self.post_json(self.webhook_url, payload)
            return
        fields = {k: v if isinstance(v, str) else str(v) for k, v in payload.items()}
        fields.update(token=self.token, user=self.user)
        fields.setdefault("priority", str(self.priority))
        if self.device:
            fields.setdefault("device", self.device)
        self.post_form(PUSHOVER_API, fields)


class _JsonWebhook(Notifier):
    def __init__(self, template: dict, url: str, headers: dict[str, str] | None = None, timeout: float = 20.0):
        super().__init__(template, timeout)
        self.url, self.headers = url, headers or {}

    def send(self, n: Notification) -> None:
        self.post_json(self.url, self.payload(n), self.headers)


class DiscordNotifier(_JsonWebhook):
    """Discord channel webhook (Server Settings → Integrations → Webhooks)."""

    type = "discord"


class SlackNotifier(_JsonWebhook):
    """Slack incoming webhook (also Mattermost and other Slack-compatible hooks)."""

    type = "slack"


class WebhookNotifier(_JsonWebhook):
    """Any service that accepts a JSON POST."""

    type = "webhook"


REGISTRY: dict[str, type[Notifier]] = {
    cls.type: cls for cls in (PushoverNotifier, DiscordNotifier, SlackNotifier, WebhookNotifier)
}
