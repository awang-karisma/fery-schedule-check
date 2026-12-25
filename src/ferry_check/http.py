"""HTTP session factory. Plain HTTP (no browser), via curl_cffi.

curl_cffi gives a browser-like TLS fingerprint, which the Ferizy API gateway's WAF
requires; plain ``requests`` is rejected there.

Sessions retry a request when the connection fails (refused, reset, closed early,
connect timeout). HTTP error statuses are not retried: they come back as responses.
"""

from __future__ import annotations

import logging
import time

from curl_cffi import requests
from curl_cffi.requests.exceptions import ConnectionError as CurlConnectionError

IMPERSONATE = "chrome"
RETRIES = 2                # extra attempts after the first
RETRY_BACKOFF = (2.0, 5.0)  # seconds to wait before retry 1, 2, ...

log = logging.getLogger(__name__)


class HttpError(RuntimeError):
    pass


class RetrySession(requests.Session):
    """curl_cffi Session that retries requests that fail at the connection level."""

    def __init__(self, *args, retries: int = RETRIES, backoff=RETRY_BACKOFF, sleep=time.sleep, **kwargs):
        super().__init__(*args, **kwargs)
        self.retries = retries
        self.backoff = tuple(backoff)
        self._sleep = sleep

    def request(self, method, url, *args, **kwargs):
        for attempt in range(self.retries + 1):
            try:
                return super().request(method, url, *args, **kwargs)
            except CurlConnectionError as exc:
                if attempt >= self.retries:
                    raise
                wait = self.backoff[min(attempt, len(self.backoff) - 1)] if self.backoff else 0
                log.warning("%s %s: %s; retrying in %.0fs (%d/%d)",
                            method, url.split("?")[0], exc.__class__.__name__, wait, attempt + 1, self.retries)
                self._sleep(wait)


def new_session(timeout: float = 30.0, headers: dict[str, str] | None = None) -> requests.Session:
    session = RetrySession(impersonate=IMPERSONATE, timeout=timeout)
    if headers:
        session.headers.update(headers)
    return session


def check(response, what: str) -> None:
    if response.status_code >= 400:
        snippet = (response.text or "")[:200].replace("\n", " ")
        hint = " (blocked by WAF?)" if "Web Page Blocked" in (response.text or "") else ""
        raise HttpError(f"{what}: HTTP {response.status_code}{hint}: {snippet}")
