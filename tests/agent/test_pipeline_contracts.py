"""Functional regression tests; shared setup lives in tests.support."""

from src.agent.diagnosis import Diagnosis
from src.agent.diagnosis import diagnose_vector
from src.agent.strategy.base import choose_repair
from src.verifier.service import VerificationService
from src.data.constraints import freeze
from src.data.constraints import FrozenConstraints
from src.runstate import Workspace
from src.agent.strategy import RulePolicy
from src.agent.strategy.base import Action
from src.data.constraints import Constraint, Type
from src.verifier.state import State, Verdict
from src.verifier.vector import SatisfactionVector
from tests.fakes import FakeParser
import pytest
from src.verifier.observation import repair_feedback
from src.core.errors import HarnessError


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


def test_parse_contract_freezes():
    frozen = freeze(FakeParser(_cons()).parse("p"))
    assert isinstance(frozen, FrozenConstraints)
    assert frozen.ids() == ["c1", "c2"]
    assert frozen.by_id("c1").type is Type.COUNT
    assert len(frozen.of_type(Type.ATTRIBUTE)) == 1
    try:
        frozen.append("x")
    except AttributeError:
        return
    raise AssertionError("冻结集合不应可修改")


def test_verify_diagnose_contract():
    d = FakeDiagnoser()
    vector = SatisfactionVector(VerificationService(FakeJudge([State.SAT, State.VIO])).verify("img", _cons()))
    diags = diagnose_vector(d, vector, _cons())
    assert len(vector) == 2
    assert vector.blocking_ids() == ["c2"]
    assert len(diags) == 1          # 只对阻塞分量诊断
    assert diags[0].constraint_id == "c2"
    assert d.calls == 1


def test_verify_diagnose_skips_when_disabled():
    d = FakeDiagnoser()
    vector = SatisfactionVector(VerificationService(FakeJudge([State.VIO, State.VIO])).verify("img", _cons()))
    diags = diagnose_vector(d, vector, _cons(), enabled=False)
    assert diags == [] and d.calls == 0


def test_verify_diagnose_no_call_when_all_satisfied():
    d = FakeDiagnoser()
    vector = SatisfactionVector(VerificationService(FakeJudge([State.SAT, State.SAT])).verify("img", _cons()))
    diags = diagnose_vector(d, vector, _cons())
    assert diags == [] and d.calls == 0


def test_repair_contract_delegates():
    ws = Workspace("p")
    ws.constraints = _cons()
    vector = SatisfactionVector([Verdict("c1", State.SAT, "", 1.0, ""),
                                 Verdict("c2", State.VIO, "", 0.0, "")])
    action = choose_repair(RulePolicy(), ws, vector, [])
    assert isinstance(action, Action)
    assert action.constraint_id == "c2"


def test_repair_contract_accepts_by_default():
    ws = Workspace("p")
    ws.constraints = _cons()
    vector = SatisfactionVector([Verdict("c1", State.SAT, "", 1.0, ""),
                                 Verdict("c2", State.SAT, "", 1.0, "")])
    assert choose_repair(RulePolicy(), ws, vector, []).kind == "accept"


@pytest.mark.parametrize("issues,expected", [(["incomplete_checks"], False),
                                          (["participant_count_conflict"], False),
                                          (["invalid_shared_observation"], False),
                                          (["ambiguous_instance_structure"], True),
                                          (["ambiguous_instance_structure", "incomplete_checks"], False)])
def test_mixed_feedback_filters_diagnosis_and_rule_targets(issues, expected):
    from src.agent.diagnosis import RuleDiagnoser
    cs = _cons()
    valid = Verdict("c1", State.VIO, "missing subject", 0.0, observation_status="validated")
    invalid = Verdict("c2", State.UNC, "report", .5, observation_status="invalid", issues=issues)
    vector = SatisfactionVector([valid, invalid])
    fake = FakeDiagnoser()
    assert {d.constraint_id for d in diagnose_vector(fake, vector, cs)} == ({"c1", "c2"} if expected else {"c1"})
    assert fake.calls == 1
    direct = RuleDiagnoser().diagnose(vector.to_dicts(), cs)
    assert {d.constraint_id for d in direct} == ({"c1", "c2"} if expected else {"c1"})
    info = repair_feedback(vector)
    assert info["repairable"] == (["c1", "c2"] if expected else ["c1"])
    assert bool(info["report_errors"]) is not expected
    ws = Workspace("p")
    ws.constraints = cs
    chosen = choose_repair(RulePolicy(), ws, vector, direct)
    assert chosen.constraint_id == "c1"
    assert invalid.state is State.UNC and invalid.issues == issues


def test_all_report_errors_do_not_call_llm_diagnosis_or_repair_decider():
    from types import SimpleNamespace
    from src.agent.diagnosis import LLMDiagnoser
    def forbidden(*args):
        raise AssertionError("Must not request diagnosis or decision for report errors")
    vector = SatisfactionVector([Verdict("c1", State.UNC, "", .5,
                                        observation_status="invalid", issues=["missing_checks"])])
    diagnoser = LLMDiagnoser(SimpleNamespace(complete_json=forbidden))
    assert diagnose_vector(diagnoser, vector, _cons()) == []
    assert diagnoser.diagnose(vector.to_dicts(), _cons()) == []
    with pytest.raises(HarnessError) as exc:
        choose_repair(SimpleNamespace(choose=forbidden), Workspace("p"), vector, [])
    assert exc.value.code == "unreliable_target_feedback"


def test_repair_contract_rejects_decider_selecting_report_error():
    from types import SimpleNamespace
    vector = SatisfactionVector([Verdict("c1", State.VIO, "missing", 0),
                                 Verdict("c2", State.UNC, "", .5, observation_status="invalid", issues=["missing_checks"])])
    seen = []
    def choose(ws, rows, diagnoses):
        seen.extend(v["constraint_id"] for v in rows)
        return Action("edit", "c2")
    with pytest.raises(HarnessError):
        choose_repair(SimpleNamespace(choose=choose), Workspace("p"), vector, [])
    assert seen == ["c1"]
