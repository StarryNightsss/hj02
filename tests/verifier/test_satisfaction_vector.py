"""Functional regression tests; shared setup lives in tests.support."""

from src.verifier.state import State, Verdict
from src.verifier.vector import SatisfactionVector


def _v(cid, state=State.SAT, score=1.0):
    return Verdict(cid, state, "", score, "")


def test_empty_vector_is_not_full():
    assert not SatisfactionVector().full()


def test_full_requires_all_satisfied():
    v = SatisfactionVector([_v("c1"), _v("c2")])
    assert v.full()
    v2 = SatisfactionVector([_v("c1"), _v("c2", State.UNC, 0.5)])
    assert not v2.full()


def test_blocking_and_ids():
    v = SatisfactionVector([_v("c1"), _v("c2", State.VIO, 0.0), _v("c3", State.UNC, 0.4)])
    assert v.blocking_ids() == ["c2", "c3"]
    assert len(v.blocking()) == 2


def test_coverage():
    v = SatisfactionVector([_v("c1"), _v("c2", State.VIO, 0.0)])
    assert v.coverage() == 1
    assert abs(v.coverage_ratio() - 0.5) < 1e-9


def test_scores_and_means():
    v = SatisfactionVector([_v("c1", score=1.0), _v("c2", score=0.5)])
    assert v.scores() == [1.0, 0.5]
    assert abs(v.mean_score() - 0.75) < 1e-9
    assert 0.6 < v.geomean_score() < 0.75


def test_geomean_zero_when_any_zero():
    v = SatisfactionVector([_v("c1", score=1.0), _v("c2", State.VIO, 0.0)])
    assert v.geomean_score() < 0.01      # 1e-6 下限开方 ≈ 1e-3


def test_by_id_and_roundtrip():
    v = SatisfactionVector([_v("c1", score=0.7)])
    assert v.by_id("c1").score == 0.7
    assert v.by_id("zzz") is None
    v2 = SatisfactionVector.from_dicts(v.to_dicts())
    assert v2.by_id("c1").state is State.SAT


def test_states():
    v = SatisfactionVector([_v("c1"), _v("c2", State.VIO, 0.0)])
    assert v.states() == [State.SAT, State.VIO]
