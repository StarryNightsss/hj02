"""Focused error classification or tool-contract regressions."""

from src.agent.tools.base import Tool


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

