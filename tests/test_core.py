from src.agent.tools.base import Tool
from src.core.errors import BudgetExceeded, HarnessError, classify
from src.core.ledger import Ledger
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


def test_ledger_counts():
    led = Ledger()
    led.add_exec()
    led.add_exec(2)
    led.add_llm({"prompt_tokens": 10, "completion_tokens": 5})
    led.add_call()
    s = led.summary()
    assert s["exec"] == 3
    assert s["calls"] == 2
    assert s["in_tokens"] == 10 and s["out_tokens"] == 5
    assert s["secs"] >= 0


def test_tool_runs():
    tool = Tool("add", "add numbers", {"type": "object"}, read_only=False,
                execute=lambda a, b: a + b)
    assert tool.run(a=1, b=2) == 3
    assert tool.declaration()["name"] == "add"


def test_tool_without_execute():
    try:
        Tool("x", "", {}).run()
    except NotImplementedError:
        return
    raise AssertionError
