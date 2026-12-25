"""HTTP session factory. Plain HTTP (no browser), via curl_cffi.

curl_cffi gives a browser-like TLS fingerprint, which the Ferizy API gateway's WAF
requires; plain ``requests`` is rejected there.
"""

from __future__ import annotations

from curl_cffi import requests

IMPERSONATE = "chrome"


class HttpError(RuntimeError):
    pass


def new_session(timeout: float = 30.0, headers: dict[str, str] | None = None) -> requests.Session:
    session = requests.Session(impersonate=IMPERSONATE, timeout=timeout)
    if headers:
        session.headers.update(headers)
    return session


def check(response, what: str) -> None:
    if response.status_code >= 400:
        snippet = (response.text or "")[:200].replace("\n", " ")
        hint = " (blocked by WAF?)" if "Web Page Blocked" in (response.text or "") else ""
        raise HttpError(f"{what}: HTTP {response.status_code}{hint}: {snippet}")
