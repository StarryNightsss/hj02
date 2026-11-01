from src.baselines.baselines import run_bestofn, run_direct
from src.core.ledger import Ledger
from src.data.constraints import Constraint, Type
from src.verifier.state import State
from tests.fakes import FakeGenerator, FakeJudge


def _cons():
    return [Constraint("c1", Type.COUNT, "t", "cat", {"mode": "exist", "n": 1})]


def test_run_direct_single_exec():
    led = Ledger()
    img = run_direct(FakeGenerator(), "p", led)
    assert img.startswith("fake://")
    assert led.exec == 1


def test_run_bestofn_budget():
    led = Ledger()
    img, cands = run_bestofn(FakeGenerator(), FakeJudge(ok_every=3), "p", _cons(), 8, led)
    assert led.exec == 8 and led.calls == 8
    assert img and len(cands) == 8


def test_bestofn_returns_all_candidates():
    _, cands = run_bestofn(FakeGenerator(), FakeJudge(ok_every=3), "p", _cons(), 4, Ledger())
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
    _, cands = run_bestofn(gen, FakeJudge(ok_every=3), "p", _cons(), 8, led)
    assert len(cands) == 8
    assert led.exec == 9, f"应为 8 张 + 1 次失败重试 = 9，实际 {led.exec}"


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
    img = run_direct(FailOnce(), "p", led)
    assert img == "fake://ok"
    assert led.exec == 2, "失败那次也要记账"
