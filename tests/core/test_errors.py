"""Focused error classification or tool-contract regressions."""

import pytest
from src.core.errors import BudgetExceeded, HarnessError, classify
from src.core.llm import ApiError


def test_classify_api_errors():
    assert classify(ApiError(403, "access_denied", "x", "u")).terminal
    assert classify(ApiError(401, "bad", "x", "u")).code == "auth_denied"
    assert classify(ApiError(429, "rl", "x", "u")).code == "rate_limited"
    e = classify(ApiError(503, "down", "x", "u"))
    assert e.code == "upstream_unavailable" and e.retryable


def test_classify_other():
    assert classify(TimeoutError("t")).retryable
    assert classify(ValueError("bad json")).code == "parse_error"
    assert classify(RuntimeError("boom")).terminal
    assert classify(BudgetExceeded("e", "exec_budget")).code == "exec_budget"
    assert classify(HarnessError("h", "tool_budget")).code == "tool_budget"


@pytest.mark.parametrize("error_name", ["Timeout", "ConnectionError"])
def test_requests_transport_errors_are_retryable(error_name):
    import requests.exceptions
    from src.core.errors import classify
    error = getattr(requests.exceptions, error_name)("transport interrupted")
    result = classify(error, "generate")
    assert result.retryable and result.code == "timeout"

