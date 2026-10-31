from src.agent.diagnosis import Diagnosis, RuleDiagnoser
from src.agent.runstate import FAMILY_ORDER
from src.data.constraints import Constraint, Type


def _c(cid, t):
    return Constraint(cid, t, "text")


def test_rule_diagnose_missing_object():
    diags = RuleDiagnoser().diagnose(
        [{"constraint_id": "c1", "state": "violated", "score": 0.0, "evidence": "图中没有猫"}],
        [_c("c1", Type.COUNT)])
    assert diags[0].failure_type == "missing_object"
    assert diags[0].localizable is True


def test_rule_diagnose_wrong_count_not_local():
    diags = RuleDiagnoser().diagnose(
        [{"constraint_id": "c1", "state": "violated", "score": 0.0, "evidence": "图中多了两只猫"}],
        [_c("c1", Type.COUNT)])
    assert diags[0].failure_type == "wrong_count"
    assert diags[0].localizable is False


def test_rule_diagnose_by_type():
    d = RuleDiagnoser().diagnose(
        [{"constraint_id": "a", "state": "violated", "score": 0.0, "evidence": ""},
         {"constraint_id": "s", "state": "violated", "score": 0.0, "evidence": ""},
         {"constraint_id": "at", "state": "violated", "score": 0.0, "evidence": ""}],
        [_c("a", Type.ACTION), _c("s", Type.SPATIAL), _c("at", Type.ATTRIBUTE)])
    m = {x.constraint_id: x for x in d}
    assert m["a"].failure_type == "wrong_action" and m["a"].localizable
    assert m["s"].failure_type == "wrong_relation" and not m["s"].localizable
    assert m["at"].failure_type == "wrong_attribute" and m["at"].localizable


def test_rule_diagnose_skips_satisfied():
    assert RuleDiagnoser().diagnose(
        [{"constraint_id": "c1", "state": "satisfied", "score": 1.0, "evidence": ""}],
        [_c("c1", Type.COUNT)]) == []


def test_diagnosis_serializes():
    d = Diagnosis("c1", "missing_object", True, "Add a cat", "主体不存在")
    assert d.to_dict()["localizable"] is True


def test_family_order():
    assert FAMILY_ORDER == ["count", "spatial", "attribute", "action"]
