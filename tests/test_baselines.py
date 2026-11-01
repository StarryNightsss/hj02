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
    seen = []
    _, cands = run_bestofn(FakeGenerator(), FakeJudge(ok_every=3), "p", _cons(), 4,
                           Ledger(), on_candidate=lambda i, img, v: seen.append(i))
    assert [c["index"] for c in cands] == [1, 2, 3, 4]
    assert seen == [1, 2, 3, 4]
    assert all(c["image"].startswith("fake://") for c in cands)


def test_bestofn_picks_highest_satisfied():
    _, cands = run_bestofn(FakeGenerator(), FakeJudge(ok_every=3), "p", _cons(), 8, Ledger())
    best = max(c["satisfied"] for c in cands)
    img, ret = run_bestofn(FakeGenerator(), FakeJudge(ok_every=3), "p", _cons(), 8, Ledger())
    chosen = next(c for c in ret if c["image"] == img)
    assert chosen["satisfied"] == best


def test_bestofn_tie_prefers_earliest():
    class AllSame:
        def verify(self, img, cons):
            from src.verifier.state import Verdict
            return [Verdict("c1", State.SAT, "", 1.0, "")]

    img, cands = run_bestofn(FakeGenerator(), AllSame(), "p", _cons(), 3, Ledger())
    assert img == cands[0]["image"]
