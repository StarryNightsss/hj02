import pytest

from src.core.retry import retry_call
from src.core.errors import BudgetExceeded


def test_nested_retry_has_one_attempt_budget(monkeypatch):
    monkeypatch.setattr("time.sleep", lambda _: None)
    calls = []
    def fail():
        calls.append(1)
        raise TimeoutError("offline")
    with pytest.raises(TimeoutError):
        retry_call(lambda: retry_call(fail), attempts=3)
    assert len(calls) == 3
    with pytest.raises(TimeoutError):
        retry_call(fail, attempts=2)
    assert len(calls) == 5  # Context resets even after failure.


@pytest.mark.parametrize("error", [ValueError("bad response"), BudgetExceeded("spent")])
def test_terminal_failure_never_retries(error):
    calls = []
    def fail():
        calls.append(1)
        raise error
    with pytest.raises(type(error)):
        retry_call(fail)
    assert len(calls) == 1


@pytest.mark.parametrize("recover", [False, True])
def test_stream_failure_gets_only_one_retry(monkeypatch, recover):
    from requests.exceptions import ChunkedEncodingError
    monkeypatch.setattr("time.sleep", lambda _: None)
    calls = []
    def request():
        calls.append(1)
        if recover and len(calls) == 2:
            return "ok"
        raise ChunkedEncodingError("connection interrupted")
    if recover:
        assert retry_call(request) == "ok"
    else:
        with pytest.raises(ChunkedEncodingError):
            retry_call(request)
    assert len(calls) == 2
