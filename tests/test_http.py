import pytest
from curl_cffi import requests
from curl_cffi.requests.exceptions import ConnectionError as CurlConnectionError, ReadTimeout

from ferry_check.http import RetrySession, new_session


def fake_parent(monkeypatch, outcomes):
    calls = []

    def request(self, method, url, *args, **kwargs):
        calls.append((method, url))
        outcome = outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    monkeypatch.setattr(requests.Session, "request", request)
    return calls


def session(sleeps, **kw):
    return RetrySession(**{"retries": 2, "backoff": (2, 5), "jitter": 0, "sleep": sleeps.append, **kw})


def test_retries_connection_error_then_succeeds(monkeypatch):
    calls = fake_parent(monkeypatch, [CurlConnectionError("curl: (56) Connection closed abruptly"), "ok"])
    sleeps = []
    assert session(sleeps).get("https://ferizy.com/schedule/init") == "ok"
    assert calls == [("GET", "https://ferizy.com/schedule/init")] * 2
    assert sleeps == [2]


def test_gives_up_after_retries(monkeypatch):
    calls = fake_parent(monkeypatch, [CurlConnectionError("reset")] * 3)
    sleeps = []
    with pytest.raises(CurlConnectionError):
        session(sleeps).post("https://ferizy.com/schedule", data={"a": "1"})
    assert len(calls) == 3
    assert sleeps == [2, 5]


def test_does_not_retry_other_errors(monkeypatch):
    calls = fake_parent(monkeypatch, [ReadTimeout("slow")])
    with pytest.raises(ReadTimeout):
        session([]).get("https://ferizy.com/")
    assert len(calls) == 1


def test_new_session_retries():
    assert isinstance(new_session(), RetrySession)


def test_retries_connect_timeout(monkeypatch):
    # curl_cffi raises a plain Timeout (not ConnectTimeout) for curl error 28 while connecting
    from curl_cffi.requests.exceptions import Timeout
    calls = fake_parent(monkeypatch, [
        Timeout("Failed to perform, curl: (28) Connection timed out after 30000 milliseconds."), "ok"])
    sleeps = []
    assert session(sleeps).get("https://ferizy.com/") == "ok"
    assert len(calls) == 2
    assert sleeps == [2]


def test_does_not_retry_read_phase_timeout(monkeypatch):
    from curl_cffi.requests.exceptions import Timeout
    calls = fake_parent(monkeypatch, [
        Timeout("Failed to perform, curl: (28) Operation timed out after 30001 milliseconds with 0 bytes received.")])
    with pytest.raises(Timeout):
        session([]).get("https://ferizy.com/")
    assert len(calls) == 1


def test_caps_connect_timeout(monkeypatch):
    seen = []

    def request(self, method, url, *args, **kwargs):
        seen.append(kwargs.get("timeout"))
        return "ok"

    monkeypatch.setattr(requests.Session, "request", request)
    s = session([])
    s.get("https://ferizy.com/", timeout=30.0)
    s.get("https://ferizy.com/", timeout=5)
    s.get("https://ferizy.com/", timeout=(3, 20))
    assert seen == [(10.0, 30.0), 5, (3, 20)]


def test_default_backoff_is_longer_and_exponential():
    from ferry_check import http
    assert http.RETRIES == 4
    assert list(http.RETRY_BACKOFF) == sorted(http.RETRY_BACKOFF)
    assert sum(http.RETRY_BACKOFF) >= 45   # rides out a blip of most of a minute


def test_jitter_spreads_waits(monkeypatch):
    fake_parent(monkeypatch, [CurlConnectionError("reset")] * 3 + ["ok"])
    sleeps = []
    rolls = iter([0.0, 1.0, 0.5])   # random() draws: lowest, highest, middle
    s = session(sleeps, retries=3, backoff=(4, 8, 16), jitter=0.25, rand=lambda: next(rolls))
    assert s.get("https://ferizy.com/") == "ok"
    assert sleeps == [3.0, 10.0, 16.0]


def test_retry_budget_stops_retrying(monkeypatch):
    calls = fake_parent(monkeypatch, [CurlConnectionError("reset")] * 10)
    sleeps = []
    s = session(sleeps, retries=4, backoff=(2, 5, 15, 30), budget=10)
    with pytest.raises(CurlConnectionError):
        s.get("https://ferizy.com/a")
    assert sleeps == [2, 5]          # the 15 s wait would exceed the 10 s budget
    assert len(calls) == 3
    with pytest.raises(CurlConnectionError):
        s.get("https://ferizy.com/b")   # 3 s left: one 2 s retry, then the 5 s wait is over budget
    assert len(calls) == 5
    assert sleeps == [2, 5, 2]
    with pytest.raises(CurlConnectionError):
        s.get("https://ferizy.com/c")   # 1 s left: fails at once
    assert len(calls) == 6
    assert sleeps == [2, 5, 2]
