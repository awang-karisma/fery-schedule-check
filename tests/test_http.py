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


def session(sleeps):
    return RetrySession(retries=2, backoff=(2, 5), sleep=sleeps.append)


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
