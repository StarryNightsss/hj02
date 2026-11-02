"""Functional regression tests; shared setup lives in tests.support."""

import pytest
from src.agent.harness import Harness
from src.baselines.baselines import run_bestofn, run_direct
from src.core.errors import BudgetExceeded, HarnessError
from src.core.execution import ImageExecutor, bind_executor
from src.core.ledger import Ledger
from tests.fakes import FakeGenerator, FakeJudge, FakeParser
from tests.support import ScriptedChat, make_cfg, one_count_constraint_list


def test_budget_reserves_failed_attempt():
    class Fail(FakeGenerator):
        def generate(self, prompt):
            self.n += 1
            raise ConnectionError("temporary")
    gen, led = Fail(), Ledger()
    executor = ImageExecutor(gen, led, 1)
    with pytest.raises(ConnectionError):
        executor.generate("p")
    with pytest.raises(BudgetExceeded):
        executor.generate("p")
    assert gen.n == led.exec == 1


@pytest.mark.parametrize("mode", ["b0", "b1", "loop", "rule"])
def test_shared_image_gateway_counts_same_failure_sequence(tmp_path, monkeypatch, mode):
    monkeypatch.setattr("src.agent.harness.time.sleep", lambda _: None)
    class FailOnce:
        def __init__(self):
            self.n = 0
        def generate(self, prompt):
            self.n += 1
            if self.n == 1:
                raise ConnectionError("temporary")
            return f"fake://img_{self.n}"
        def edit(self, image, instruction):
            return self.generate(instruction)
    gen, ledger = FailOnce(), Ledger()
    if mode == "b0":
        with pytest.raises(HarnessError):
            run_direct(gen, "p", ledger)
        assert gen.n == ledger.exec == 1
    elif mode == "b1":
        image, _ = run_bestofn(gen, FakeJudge(ok_every=3), "p", one_count_constraint_list(), 3, ledger)
        assert image == "fake://img_3" and gen.n == ledger.exec == 3
    else:
        chat = ScriptedChat([{"tool_calls": [{"name": "edit", "arguments": {
            "image": "fake://img_2", "constraint_id": "c1"}}]}])
        h = Harness(gen, FakeJudge(ok_every=3), FakeParser(one_count_constraint_list()), chat,
                    make_cfg(mode=mode, budget=3, ablation={"no_rewrites": True}),
                    str(tmp_path), ledger=ledger)
        ws = h.run("p", mode)
        assert ws.accepted and gen.n == ledger.exec == 3
    assert len([e for e in ledger.events if e["event"] == "image_started"]) == gen.n
    failed = [e for e in ledger.events if e["event"] == "image_failed"]
    assert len(failed) == 1 and failed[0]["error"]["code"] == "timeout"
    assert failed[0]["duration_ms"] >= 0


def test_existing_executor_is_not_rewrapped_or_recharged():
    ledger = Ledger()
    gen = bind_executor(FakeGenerator(), ledger, 1)
    assert bind_executor(gen, ledger, 99) is gen
    gen.generate("p")
    with pytest.raises(BudgetExceeded):
        gen.edit("a", "b")
    assert ledger.exec == 1 and gen.remaining == 0
    with pytest.raises(ValueError):
        bind_executor(gen, Ledger(), 1)


def test_empty_tool_image_is_failed_attempt():
    from src.core.execution import ImageExecutor
    ledger = Ledger()
    executor = ImageExecutor(None, ledger, 1)
    with pytest.raises(ValueError):
        executor.call("edit", lambda: {"image": ""})
    assert ledger.exec == 1 and executor.remaining == 0
    assert ledger.events[-1]["event"] == "image_failed"
