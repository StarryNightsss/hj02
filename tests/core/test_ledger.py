"""Functional regression tests; shared setup lives in tests.support."""

from src.core.ledger import Ledger


def test_ledger_counts():
    l = Ledger()
    l.add_exec(2)
    l.add_call(10, 20)
    s = l.summary()
    assert s["exec"] == 2
    assert s["calls"] == 1
    assert s["in_tokens"] == 10
    assert s["out_tokens"] == 20


def test_add_llm_from_usage():
    l = Ledger()
    l.add_llm({"prompt_tokens": 100, "completion_tokens": 25})
    l.add_llm({})
    s = l.summary()
    assert s["calls"] == 2
    assert s["in_tokens"] == 100
    assert s["out_tokens"] == 25


def test_ledger_mixed_exec_and_llm_counts():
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
