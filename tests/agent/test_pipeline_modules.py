"""Functional regression tests; shared setup lives in tests.support."""

from src.agent.diagnosis import Diagnosis
from src.agent.modules import ParseModule, RepairModule, VerifyDiagnoseModule
from src.agent.modules.parse import FrozenConstraints
from src.agent.runstate import Workspace
from src.agent.strategy import RandomPolicy, RulePolicy
from src.agent.strategy.base import Action
from src.data.constraints import Constraint, Type
from src.verifier.state import State, Verdict
from src.verifier.vector import SatisfactionVector
from tests.fakes import FakeParser


class FakeJudge:
    def __init__(self, states):
        self.states = states

    def verify(self, image_ref, constraints):
        return [Verdict(c.id, s, "", 1.0 if s is State.SAT else 0.0, "")
                for c, s in zip(constraints, self.states)]


class FakeDiagnoser:
    def __init__(self):
        self.calls = 0

    def diagnose(self, verdicts, constraints=None):
        self.calls += 1
        return [Diagnosis(v["constraint_id"], "wrong_attribute", True, "", "")
                for v in verdicts]


def _cons():
    return [Constraint("c1", Type.COUNT, "t", "cat", {"mode": "exist", "n": 1}),
            Constraint("c2", Type.ATTRIBUTE, "t", "cat", {"attr": "color", "value": "red"})]


def test_parse_module_freezes():
    mod = ParseModule(FakeParser(_cons()))
    frozen = mod.run("p")
    assert isinstance(frozen, FrozenConstraints)
    assert frozen.ids() == ["c1", "c2"]
    assert frozen.by_id("c1").type is Type.COUNT
    assert len(frozen.of_type(Type.ATTRIBUTE)) == 1
    try:
        frozen.append("x")
    except AttributeError:
        return
    raise AssertionError("冻结集合不应可修改")


def test_verify_diagnose_module():
    d = FakeDiagnoser()
    mod = VerifyDiagnoseModule(FakeJudge([State.SAT, State.VIO]), d)
    vector, diags = mod.run("img", _cons())
    assert len(vector) == 2
    assert vector.blocking_ids() == ["c2"]
    assert len(diags) == 1          # 只对阻塞分量诊断
    assert diags[0].constraint_id == "c2"
    assert d.calls == 1


def test_verify_diagnose_skips_when_disabled():
    d = FakeDiagnoser()
    mod = VerifyDiagnoseModule(FakeJudge([State.VIO, State.VIO]), d, enabled=False)
    _, diags = mod.run("img", _cons())
    assert diags == [] and d.calls == 0


def test_verify_diagnose_no_call_when_all_satisfied():
    d = FakeDiagnoser()
    mod = VerifyDiagnoseModule(FakeJudge([State.SAT, State.SAT]), d)
    _, diags = mod.run("img", _cons())
    assert diags == [] and d.calls == 0


def test_repair_module_delegates():
    ws = Workspace("p")
    ws.constraints = _cons()
    vector = SatisfactionVector([Verdict("c1", State.SAT, "", 1.0, ""),
                                 Verdict("c2", State.VIO, "", 0.0, "")])
    mod = RepairModule(RandomPolicy(seed=1))
    action = mod.run(ws, vector, [])
    assert isinstance(action, Action)
    assert mod.strategy == "random"


def test_repair_module_accepts_by_default():
    ws = Workspace("p")
    ws.constraints = _cons()
    vector = SatisfactionVector([Verdict("c1", State.SAT, "", 1.0, ""),
                                 Verdict("c2", State.SAT, "", 1.0, "")])
    assert RepairModule(RulePolicy()).run(ws, vector, []).kind == "accept"
