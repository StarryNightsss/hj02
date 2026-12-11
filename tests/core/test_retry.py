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
