"""Functional regression tests; shared setup lives in tests.support."""

from types import SimpleNamespace
import pytest
from src.agent.diagnosis import Diagnosis, LLMDiagnoser, RuleDiagnoser, apply_history
from src.data.constraints import FAMILY_ORDER
from src.data.constraints import Constraint, Type
from tests.support import carrying_constraint, chase_constraint, legacy_verdict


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


def test_sculpture_keyword_does_not_prove_unrepairable():
    """证据说主体是静态雕塑时，局部编辑救不了，应当交给重采样。"""
    c = Constraint("c10", Type.ACTION, "playing with", "raccoons",
                   {"action": "playing", "object": "koalas"})
    d = RuleDiagnoser().diagnose(
        [{"constraint_id": "c10", "state": "violated", "score": 0.0,
          "evidence": "均为静态石雕，无任何动态交互姿态"}], [c])[0]
    assert d.failure_type == "wrong_action"
    assert d.localizable is True
    assert d.difficulty == "moderate"
    assert d.edit_instruction


def test_edit_instruction_is_executable():
    """可修时给出的指令必须是模板渲染出来的，不是占位符。"""
    c = Constraint("c7", Type.ATTRIBUTE, "made of stone", "raccoons",
                   {"attr": "material", "value": "stone"})
    d = RuleDiagnoser().diagnose(
        [{"constraint_id": "c7", "state": "violated", "score": 0.0,
          "evidence": "看起来是毛绒质感"}], [c])[0]
    assert d.localizable
    assert "stone" in d.edit_instruction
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


def test_static_animal_is_editable():
    d = RuleDiagnoser().diagnose([{"constraint_id": "c1", "state": "violated",
                                  "evidence": "火烈鸟静止站立，没有动作"}], [chase_constraint()])[0]
    assert d.localizable


@pytest.mark.parametrize("evidence", ["standing still", "stone sculpture", "wrong orientation", ""])
def test_difficulty_is_not_keyword_impossibility(evidence):
    d = RuleDiagnoser().diagnose([{**legacy_verdict(), "evidence": evidence}], [carrying_constraint()])[0]
    assert d.localizable
    assert d.difficulty in ("moderate", "unknown")
    assert 0 <= d.confidence <= 1
    assert d.evidence == evidence


def test_llm_diagnosis_rejects_string_boolean_and_invalid_confidence():
    chat = SimpleNamespace(complete_json=lambda *args: {"diagnoses": [{"constraint_id": "c1",
        "localizable": "false", "confidence": float("nan"), "difficulty": "impossible"}]})
    d = LLMDiagnoser(chat).diagnose([legacy_verdict()], [carrying_constraint()])[0]
    assert not d.localizable and d.confidence == 0 and d.difficulty == "unknown"


def test_history_advice_does_not_change_repairability():
    d = RuleDiagnoser().diagnose([legacy_verdict()], [carrying_constraint()])[0]
    t = {"action": {"kind": "edit", "constraint_id": "c1"}, "status": "verified",
         "before": [legacy_verdict()], "after": [legacy_verdict()]}
    apply_history([d], [t, t])
    assert d.recommendation == "switch_strategy_or_parent"
    assert d.localizable
