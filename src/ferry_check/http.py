"""HTTP session factory. Plain HTTP (no browser), via curl_cffi.

curl_cffi gives a browser-like TLS fingerprint, which the Ferizy API gateway's WAF
requires; plain ``requests`` is rejected there.

Sessions retry a request when the connection fails (refused, reset, closed early,
connect timeout), with exponential backoff and jitter. Each session may spend at most
RETRY_BUDGET seconds waiting between retries; after that, failures are raised at once, so a
site that stays down cannot stretch a run towards the job timeout. A timeout while waiting for the response is not retried, nor are HTTP
error statuses: those come back as responses. Connecting is capped at CONNECT_TIMEOUT
seconds, so an unreachable site fails in well under a minute even with retries.
"""

from __future__ import annotations

import logging
import random
import time

from curl_cffi import requests
from curl_cffi.requests.exceptions import ConnectionError as CurlConnectionError, Timeout as CurlTimeout

IMPERSONATE = "chrome"
RETRIES = 4                            # extra attempts after the first
RETRY_BACKOFF = (2.0, 5.0, 15.0, 30.0)  # seconds to wait before retry 1, 2, ... (about 50 s in all)
RETRY_JITTER = 0.25                    # each wait varies by up to ±25 %
RETRY_BUDGET = 60.0                    # most seconds one session spends waiting to retry (one full backoff)
CONNECT_TIMEOUT = 10.0     # seconds; a single number timeout becomes (connect, total)

# curl_cffi raises a plain Timeout for curl error 28 even while connecting; curl's message
# tells the phases apart ("Connection timed out after …" vs "Operation timed out after …").
_CONNECT_PHASE = ("connection timed out", "resolving timed out", "failed to connect")

log = logging.getLogger(__name__)


class HttpError(RuntimeError):
    pass


class RetrySession(requests.Session):
    """curl_cffi Session that retries requests that fail at the connection level."""

    def __init__(self, *args, retries: int = RETRIES, backoff=RETRY_BACKOFF, jitter: float = RETRY_JITTER,
                 budget: float = RETRY_BUDGET, sleep=time.sleep, rand=random.random, **kwargs):
        super().__init__(*args, **kwargs)
        self.retries = retries
        self.backoff = tuple(backoff)
        self.jitter = jitter
        self.budget = budget      # seconds of retry waiting left in this session
        self._sleep = sleep
        self._rand = rand

    def _wait(self, attempt: int) -> float:
        if not self.backoff:
            return 0.0
        base = self.backoff[min(attempt, len(self.backoff) - 1)]
        return base * (1 + self.jitter * (2 * self._rand() - 1)) if self.jitter else base

    def request(self, method, url, *args, **kwargs):
        t = kwargs.get("timeout")
        if isinstance(t, (int, float)) and not isinstance(t, bool) and t > CONNECT_TIMEOUT:
            kwargs["timeout"] = (CONNECT_TIMEOUT, t)
        for attempt in range(self.retries + 1):
            try:
                return super().request(method, url, *args, **kwargs)
            except (CurlConnectionError, CurlTimeout) as exc:
                if not _retryable(exc) or attempt >= self.retries:
                    raise
                wait = self._wait(attempt)
                if wait > self.budget:
                    log.warning("%s %s: %s; retry budget spent, giving up",
                                method, url.split("?")[0], exc.__class__.__name__)
                    raise
                self.budget -= wait
                log.warning("%s %s: %s; retrying in %.0fs (%d/%d)",
                            method, url.split("?")[0], exc.__class__.__name__, wait, attempt + 1, self.retries)
                self._sleep(wait)


def _retryable(exc: Exception) -> bool:
    if isinstance(exc, CurlConnectionError):
        return True
    return any(p in str(exc).lower() for p in _CONNECT_PHASE)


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
