from src.core.budget import RunBudget
from src.core.errors import AgentError, BudgetExceeded, HarnessError, classify
from src.core.llm import ApiError
from src.core.protocol import ToolCall, ToolResult, ToolSpec


def test_budget_reserve_exec():
    b = RunBudget(max_exec=2)
    b.reserve_exec(); b.reserve_exec()
    assert b.exhausted
    try:
        b.reserve_exec()
    except BudgetExceeded as e:
        assert e.code == "exec_budget"
        return
    raise AssertionError("应当抛 BudgetExceeded")


def test_budget_reserve_call_and_tokens():
    b = RunBudget(max_calls=1, max_exec=10)
    b.reserve_call()
    try:
        b.reserve_call()
    except BudgetExceeded as e:
        assert e.code == "call_budget"
    b2 = RunBudget(max_calls=10, max_tokens=10)
    b2.add_usage({"prompt_tokens": 6, "completion_tokens": 6})
    try:
        b2.reserve_call()
    except BudgetExceeded as e:
        assert e.code == "token_budget"
        return
    raise AssertionError("应当抛 token_budget")


def test_budget_add_usage_accumulates():
    b = RunBudget()
    b.add_usage({"prompt_tokens": 10, "completion_tokens": 5})
    b.add_usage({})
    assert b.in_tokens == 10 and b.out_tokens == 5
    assert b.token_used == 15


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


def test_tool_spec_runs():
    spec = ToolSpec("add", "add numbers", {"type": "object"}, read_only=False,
                    execute=lambda a, b: a + b)
    assert spec.run(a=1, b=2) == 3
    assert spec.declaration()["name"] == "add"


def test_tool_spec_without_execute():
    try:
        ToolSpec("x").run()
    except NotImplementedError:
        return
    raise AssertionError


def test_tool_result_and_call():
    c = ToolCall("1", "gen", {"prompt": "p"})
    r = ToolResult("1", "img://1", False)
    assert c.name == "gen" and not r.is_error
