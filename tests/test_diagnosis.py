from src.agent.diagnosis import Diagnosis, RuleDiagnoser
from src.agent.runstate import FAMILY_ORDER
from src.data.constraints import Constraint, Type


def _c(cid, t, text="text", params=None):
    return Constraint(cid, t, text, "cat", params or {})


def test_rule_diagnose_missing_object():
    diags = RuleDiagnoser().diagnose(
        [{"constraint_id": "c1", "state": "violated", "score": 0.0, "evidence": "图中没有猫"}],
        [_c("c1", Type.COUNT, params={"mode": "exact", "n": 2})])
    assert diags[0].failure_type == "missing_object"
    assert diags[0].localizable is True
    assert "Add" in diags[0].edit_instruction


def test_rule_diagnose_wrong_count_not_local():
    diags = RuleDiagnoser().diagnose(
        [{"constraint_id": "c1", "state": "violated", "score": 0.0, "evidence": "图中多了两只猫"}],
        [_c("c1", Type.COUNT, params={"mode": "exact", "n": 2})])
    assert diags[0].failure_type == "wrong_count"
    assert diags[0].localizable is False
    assert diags[0].edit_instruction == ""


def test_rule_diagnose_by_type():
    d = RuleDiagnoser().diagnose(
        [{"constraint_id": "a", "state": "violated", "score": 0.0, "evidence": ""},
         {"constraint_id": "s", "state": "violated", "score": 0.0, "evidence": ""},
         {"constraint_id": "at", "state": "violated", "score": 0.0, "evidence": ""}],
        [_c("a", Type.ACTION), _c("s", Type.SPATIAL), _c("at", Type.ATTRIBUTE)])
    m = {x.constraint_id: x for x in d}
    assert m["a"].failure_type == "wrong_action" and m["a"].localizable
    assert m["s"].failure_type == "wrong_relation" and m["s"].localizable
    assert m["at"].failure_type == "wrong_attribute" and m["at"].localizable


def test_static_action_is_not_localizable():
    """证据说主体是静态雕塑时，局部编辑救不了，应当交给重采样。"""
    c = Constraint("c10", Type.ACTION, "playing with", "raccoons",
                   {"action": "playing", "object": "koalas"})
    d = RuleDiagnoser().diagnose(
        [{"constraint_id": "c10", "state": "violated", "score": 0.0,
          "evidence": "均为静态石雕，无任何动态交互姿态"}], [c])[0]
    assert d.failure_type == "wrong_action"
    assert d.localizable is False
    assert d.edit_instruction == ""


def test_edit_instruction_is_executable():
    """可修时给出的指令必须是模板渲染出来的，不是占位符。"""
    c = Constraint("c7", Type.ATTRIBUTE, "made of stone", "raccoons",
                   {"attr": "material", "value": "stone"})
    d = RuleDiagnoser().diagnose(
        [{"constraint_id": "c7", "state": "violated", "score": 0.0,
          "evidence": "看起来是毛绒质感"}], [c])[0]
    assert d.localizable
    assert "made of stone" in d.edit_instruction
    assert "Keep the existing subjects" in d.edit_instruction


def test_rule_diagnose_skips_satisfied():
    assert RuleDiagnoser().diagnose(
        [{"constraint_id": "c1", "state": "satisfied", "score": 1.0, "evidence": ""}],
        [_c("c1", Type.COUNT)]) == []


def test_diagnosis_serializes():
    d = Diagnosis("c1", "missing_object", True, "Add a cat", "主体不存在")
    assert d.to_dict()["localizable"] is True


def test_family_order():
    assert FAMILY_ORDER == ["count", "spatial", "attribute", "action"]
