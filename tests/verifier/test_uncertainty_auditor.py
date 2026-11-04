"""Functional regression tests; shared setup lives in tests.support."""

from src.agent.auditor import UncertaintyAuditor, apply_override, overridable, persistent_uncertain
from src.agent.runstate import Round, Workspace
from src.data.constraints import Constraint, Type
from src.verifier.state import State, Verdict
from src.verifier.vector import SatisfactionVector
from tests.support import count_constraint, count_observation, make_cfg, parsed_verdict


def _c(cid="c1", t=Type.ATTRIBUTE, **params):
    return Constraint(cid, t, "t", "cat", params or {"attr": "color", "value": "red"})


def _v(cid="c1", state=State.UNC, score=0.5):
    return Verdict(cid, state, "", score, "")


def _ws_with_rounds(states):
    ws = Workspace("p")
    for i, s in enumerate(states, 1):
        ws.rounds.append(Round(i, f"img_{i}", [_v("c1", s).to_dict()], {}))
    return ws


class StubChat:
    def __init__(self, passed=True):
        self.passed, self.calls = passed, 0

    def vision_json(self, text, image_url):
        self.calls += 1
        return {"all_checks_passed": self.passed, "short_reason": "看起来满足"}


def test_overridable_attribute():
    assert overridable(_c(t=Type.ATTRIBUTE, attr="color", value="red"))
    assert overridable(_c(t=Type.ATTRIBUTE, attr="pose", value="lying"))


def test_not_overridable_count():
    assert not overridable(_c(t=Type.COUNT, mode="exact", n=3))


def test_not_overridable_directional_relation():
    assert not overridable(Constraint("c1", Type.SPATIAL, "t", "cat",
                                      {"relation": "left_of", "reference": "dog"}))
    assert overridable(Constraint("c1", Type.SPATIAL, "t", "cat",
                                  {"relation": "inside", "reference": "box"}))


def test_persistent_requires_consecutive_rounds():
    ws = _ws_with_rounds([State.UNC] * 2)
    vec = SatisfactionVector([_v()])
    assert persistent_uncertain(ws, vec) == vec.blocking()

    ws1 = _ws_with_rounds([State.UNC])
    assert persistent_uncertain(ws1, SatisfactionVector([_v()])) == []


def test_persistent_blocked_by_violated():
    ws = _ws_with_rounds([State.UNC, State.UNC])
    vec = SatisfactionVector([_v("c1"), _v("c2", State.VIO, 0.0)])
    assert persistent_uncertain(ws, vec) == []


def test_audit_passes_and_flips():
    ws = _ws_with_rounds([State.UNC, State.UNC])
    vec = SatisfactionVector([_v()])
    chat = StubChat(passed=True)
    res = UncertaintyAuditor(chat).audit(ws, "img", [_c()], vec)
    assert res.passed and res.flipped == ["c1"]
    assert chat.calls == 1

    out = apply_override(vec, res.flipped)
    assert out[0].state is State.SAT
    assert out[0].score >= 0.6


def test_audit_rejects_keeps_uncertain():
    ws = _ws_with_rounds([State.UNC, State.UNC])
    vec = SatisfactionVector([_v()])
    res = UncertaintyAuditor(StubChat(passed=False)).audit(ws, "img", [_c()], vec)
    assert not res.passed
    assert apply_override(vec, res.flipped)[0].state is State.UNC


def test_audit_skips_ineligible_type():
    ws = _ws_with_rounds([State.UNC, State.UNC])
    vec = SatisfactionVector([_v()])
    c = Constraint("c1", Type.COUNT, "t", "cat", {"mode": "exact", "n": 3})
    res = UncertaintyAuditor(StubChat()).audit(ws, "img", [c], vec)
    assert not res.passed
    assert "不可复核" in res.reason


def test_audit_without_chat():
    ws = _ws_with_rounds([State.UNC, State.UNC])
    res = UncertaintyAuditor(None).audit(ws, "img", [_c()], SatisfactionVector([_v()]))
    assert not res.passed


def test_audit_handles_chat_error():
    class Boom:
        def vision_json(self, t, u):
            raise RuntimeError("down")

    ws = _ws_with_rounds([State.UNC, State.UNC])
    res = UncertaintyAuditor(Boom()).audit(ws, "img", [_c()], SatisfactionVector([_v()]))
    assert not res.passed
    assert "复核失败" in res.reason


def test_apply_override_ignores_violated():
    vec = SatisfactionVector([_v(state=State.VIO, score=0.0)])
    out = apply_override(vec, ["c1"])
    assert out[0].state is State.VIO


def test_invalid_observation_does_not_trigger_extra_auditor_call(tmp_path):
    from src.agent.harness import Harness
    from tests.support import make_cfg
    from tests.fakes import FakeGenerator, FakeJudge, FakeParser
    h = Harness(FakeGenerator(), FakeJudge(), FakeParser(), None, make_cfg(), str(tmp_path))
    class NoCall:
        def audit(self, *args):
            raise AssertionError("invalid observation should not trigger an API audit")
    h.auditor = NoCall()
    v = parsed_verdict(count_constraint(), count_observation(2, ambiguous=True))
    ws, vector = Workspace("p"), SatisfactionVector([v])
    assert h._maybe_override(ws, "image", vector) is vector
    assert ws.ledger.events[-1]["event"] == "audit_skipped"


def test_boolean_audit_cannot_override_grounded_uncertainty_or_trigger_extra_call(tmp_path):
    from src.agent.harness import Harness
    from tests.fakes import FakeGenerator, FakeJudge, FakeParser
    from tests.support import action_constraint, grounded_pursuit_observation
    c = action_constraint()
    obs = grounded_pursuit_observation(c)
    obs["facts"]["subject_direction"] = "unclear"
    obs["participants"]["subject"]["members"][0]["direction"] = "unclear"
    obs["checks"][-1]["state"] = "unclear"
    v = parsed_verdict(c, obs, "uncertain")
    assert not v.issues and v.observation_status == "validated"
    vector = SatisfactionVector([v])
    assert not apply_override(vector, [c.id]).full()
    class NoCall:
        def audit(self, *args):
            raise AssertionError("no extra review without grounded observations")
    h = Harness(FakeGenerator(), FakeJudge(), FakeParser([c]), None, make_cfg(), str(tmp_path))
    h.auditor = NoCall()
    ws = Workspace("task")
    assert h._maybe_override(ws, "fake://image", vector) is vector
    assert ws.ledger.events[-1]["reason"] == "grounded_uncertainty_requires_observation_not_boolean_override"
