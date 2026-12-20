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


def test_ledger_is_thread_safe_for_parallel_judges():
    from concurrent.futures import ThreadPoolExecutor
    led = Ledger()

    def worker(_):
        for _ in range(200):
            led.add_call()
            led.add_usage({"prompt_tokens": 3, "completion_tokens": 2})
            led.record("usage", n=1)

    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(worker, range(8)))
    s = led.summary()
    assert s["calls"] == 1600
    assert s["in_tokens"] == 4800 and s["out_tokens"] == 3200
    assert len(led.events) == 1600
