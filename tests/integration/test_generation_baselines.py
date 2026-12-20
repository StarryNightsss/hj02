"""Functional regression tests; shared setup lives in tests.support."""

import pytest
from src.baselines.baselines import run_bestofn, run_direct
from src.core.errors import HarnessError
from src.core.execution import bind_executor
from src.core.ledger import Ledger
from src.data.constraints import Constraint, Type
from src.verifier.state import State, Verdict
from src.verifier.judge import VLMJudge
from tests.fakes import FakeGenerator, FakeJudge
from tests.support import one_count_constraint_list


def _cons():
    return [Constraint("c1", Type.COUNT, "t", "cat", {"mode": "exist", "n": 1})]


def test_run_direct_single_exec():
    led = Ledger()
    img = run_direct(FakeGenerator(), "p", led)
    assert img.startswith("fake://")
    assert led.exec == 1


def test_run_bestofn_budget():
    led = Ledger()
    img, cands = run_bestofn(FakeGenerator(), FakeJudge(ok_every=999), "p", _cons(), 8, led)
    assert led.exec == 8 and led.calls == 8
    assert img and len(cands) == 8


def test_bestofn_early_stops_on_first_accepted_candidate():
    led = Ledger()
    img, cands = run_bestofn(FakeGenerator(), FakeJudge(ok_every=3), "p", _cons(), 8, led)
    assert img == "fake://img_3" and len(cands) == 3 and led.exec == 3
    assert any(e.get("event") == "b1_early_stop" for e in led.events)


def test_bestofn_returns_all_candidates():
    _, cands = run_bestofn(FakeGenerator(), FakeJudge(ok_every=999), "p", _cons(), 4, Ledger())
    assert [c["index"] for c in cands] == [1, 2, 3, 4]
    assert all(c["image"].startswith("fake://") for c in cands)


def test_bestofn_picks_highest_satisfied():
    img, cands = run_bestofn(FakeGenerator(), FakeJudge(ok_every=3), "p", _cons(), 8, Ledger())
    best = max(c["satisfied"] for c in cands)
    chosen = next(c for c in cands if c["image"] == img)
    assert chosen["satisfied"] == best


def test_bestofn_tie_prefers_earliest():
    class AllSame:
        def verify(self, img, cons):
            from src.verifier.state import Verdict
            return [Verdict("c1", State.SAT, "", 1.0, "")]

    img, cands = run_bestofn(FakeGenerator(), AllSame(), "p", _cons(), 3, Ledger())
    assert img == cands[0]["image"]


def test_retry_never_exceeds_budget():
    """中途失败时只补那一张，总调用数严格等于 n。"""

    class FlakyGen(FakeGenerator):
        def __init__(self, fail_at):
            super().__init__()
            self.calls = 0
            self.fail_at = fail_at

        def generate(self, prompt):
            self.calls += 1
            if self.calls == self.fail_at:
                raise ConnectionError("temporary")
            return "fake://img" + str(self.calls)

    import src.baselines.baselines as B
    B.BACKOFF = 0
    gen, led = FlakyGen(fail_at=3), Ledger()
    _, cands = run_bestofn(gen, FakeJudge(ok_every=999), "p", _cons(), 8, led)
    assert len(cands) == 7
    assert led.exec == gen.calls == 8


def test_direct_retry_is_charged():
    class FailOnce(FakeGenerator):
        def __init__(self):
            super().__init__()
            self.calls = 0

        def generate(self, prompt):
            self.calls += 1
            if self.calls == 1:
                raise ConnectionError("temporary")
            return "fake://ok"

    import src.baselines.baselines as B
    B.BACKOFF = 0
    led = Ledger()
    import pytest
    from src.core.errors import HarnessError
    with pytest.raises(HarnessError, match="exec_budget"):
        run_direct(FailOnce(), "p", led)
    assert led.exec == 1


def test_baseline_keeps_incomplete_candidate_as_unverified():
    class EmptyJudge:
        def verify(self, image, constraints):
            return []
    image, cands = run_bestofn(FakeGenerator(), EmptyJudge(), "p", one_count_constraint_list(), 2, Ledger())
    assert image == cands[0]["image"] and len(cands) == 2
    assert all(c["verified"] is False for c in cands)
    from src.verifier.acceptance import final_selection
    rows = [{"image": c["image"], "verdicts": [v.to_dict() for v in c["verdicts"]],
             "verified": c["verified"]} for c in cands]
    result = final_selection(one_count_constraint_list(), rows, image)
    assert not result["accepted"] and result["final_validation"]["reason"] == "candidate_unverified"


def test_b0_cannot_borrow_extra_allowance_from_existing_executor():
    class Fail(FakeGenerator):
        def generate(self, prompt):
            self.n += 1
            raise ConnectionError("temporary")
    gen, ledger = Fail(), Ledger()
    executor = bind_executor(gen, ledger, 8)
    with pytest.raises(HarnessError):
        run_direct(executor, "p", ledger)
    assert gen.n == ledger.exec == 1 and executor.remaining == 0




def test_bestofn_keeps_verified_candidate_when_later_judge_fails():
    c = Constraint("c1", Type.COUNT, "one cat", "cat", {"mode": "exact", "n": 1})
    class Judge:
        def verify(self, image, constraints):
            if image == "fake://img_1":
                return [Verdict("c1", State.VIO)]
            raise ValueError("later judge returned malformed JSON")
    image, candidates = run_bestofn(FakeGenerator(), Judge(), "one cat", [c], 2, Ledger())
    assert image == "fake://img_1" and len(candidates) == 2
    assert candidates[0]["verified"] and not candidates[1]["verified"]

def test_baseline_judge_retries_are_not_multiplied(monkeypatch):
    monkeypatch.setattr("time.sleep", lambda _: None)
    class Vision:
        calls = 0
        def vision_json(self, text, image):
            self.calls += 1
            raise TimeoutError("temporary judge outage")
    vision = Vision()
    c = Constraint("c1", Type.COUNT, "one cat", "cat", {"mode": "exact", "n": 1})
    image, candidates = run_bestofn(FakeGenerator(), VLMJudge(vision), "one cat", [c], 1, Ledger())
    assert image and len(candidates) == 1 and candidates[0]["verified"] is False
    assert vision.calls == 3, f"Expected one retry policy (3 attempts); observed {vision.calls}"
