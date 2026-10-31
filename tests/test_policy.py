from src.agent.diagnosis import Diagnosis
from src.agent.policy import RandomPolicy, RulePolicy, rank_blocking
from src.agent.runstate import Round, Workspace
from src.data.constraints import Constraint, Type


def _ws(constraints):
    ws = Workspace("p")
    ws.constraints = constraints
    return ws


def _v(cid, state="violated", score=0.0):
    return {"constraint_id": cid, "state": state, "evidence": "", "score": score, "region": ""}


def _d(cid, failure="wrong_attribute", localizable=True):
    return Diagnosis(cid, failure, localizable, "", "r")


def _exist(cid, subj, sat=True):
    return Constraint(cid, Type.COUNT, f"exist {subj}", subj, {"mode": "exist", "n": 1})


def test_accept_when_all_satisfied():
    assert RulePolicy().choose(_ws([]), [_v("c1", "satisfied", 1.0)], []).kind == "accept"


def test_spatial_goes_resample():
    c = Constraint("c1", Type.SPATIAL, "在左边", "cat", {"relation": "left_of", "reference": "dog"})
    a = RulePolicy().choose(_ws([c]), [_v("c1")], [_d("c1", "wrong_relation", False)])
    assert a.kind == "resample"


def test_attribute_goes_edit_with_template():
    c = Constraint("c1", Type.ATTRIBUTE, "红色", "cat", {"attr": "color", "value": "red"})
    a = RulePolicy().choose(_ws([c]), [_v("c1")], [_d("c1", "wrong_attribute", True)])
    assert a.kind == "edit"
    assert "Change the cat so that it is red" in a.instruction
    assert "Keep the existing subjects" in a.instruction


def test_not_localizable_forces_resample():
    c = Constraint("c1", Type.ATTRIBUTE, "红色", "cat", {"attr": "color", "value": "red"})
    a = RulePolicy().choose(_ws([c]), [_v("c1")], [_d("c1", "occluded", False)])
    assert a.kind == "resample"


def test_wrong_count_goes_resample():
    c = Constraint("c1", Type.COUNT, "how many", "cat", {"mode": "exact", "n": 3})
    a = RulePolicy().choose(_ws([c]), [_v("c1")], [_d("c1", "wrong_count", True)])
    assert a.kind == "resample"


def test_missing_object_goes_edit_when_visible():
    exist = _exist("e1", "cat")
    cnt = Constraint("c1", Type.COUNT, "how many", "cat", {"mode": "exact", "n": 3})
    a = RulePolicy().choose(_ws([exist, cnt]),
                            [_v("e1", "satisfied", 1.0), _v("c1")],
                            [_d("c1", "missing_object", True)])
    assert a.kind == "edit"
    assert "Add 3 more cat" in a.instruction


def test_missing_object_resamples_when_subject_invisible():
    exist = _exist("e1", "cat")
    cnt = Constraint("c1", Type.COUNT, "how many", "cat", {"mode": "exact", "n": 3})
    a = RulePolicy().choose(_ws([exist, cnt]), [_v("e1"), _v("c1")],
                            [_d("c1", "missing_object", True)])
    assert a.kind == "resample"
    assert "不可见" in a.reason


def test_dependent_attribute_resamples_when_subject_missing():
    exist = _exist("e1", "cat")
    attr = Constraint("c1", Type.ATTRIBUTE, "红色", "cat", {"attr": "color", "value": "red"})
    a = RulePolicy().choose(_ws([exist, attr]), [_v("e1"), _v("c1")],
                            [_d("c1", "wrong_attribute", True)])
    assert a.kind == "resample"
    # 存在性排在同 subject 最前，因此先命中 e1 的重采样，而不是去改属性
    assert a.constraint_id == "e1"


def test_escalates_after_no_improvement():
    p = RulePolicy(max_repair=2)
    ws = _ws([Constraint("c1", Type.ATTRIBUTE, "红色", "cat", {"attr": "color", "value": "red"})])
    ws.rounds = [
        Round(1, "a", [_v("c1", score=0.2)], {"kind": "edit", "constraint_id": "c1"}),
        Round(2, "b", [_v("c1", score=0.2)], {"kind": "edit", "constraint_id": "c1"}),
    ]
    a = p.choose(ws, [_v("c1", score=0.2)], [_d("c1", "wrong_attribute", True)])
    assert a.kind == "resample"
    assert "未提升" in a.reason


def test_stays_edit_when_improving():
    p = RulePolicy(max_repair=2)
    ws = _ws([Constraint("c1", Type.ATTRIBUTE, "红色", "cat", {"attr": "color", "value": "red"})])
    ws.rounds = [
        Round(1, "a", [_v("c1", score=0.10)], {"kind": "edit", "constraint_id": "c1"}),
        Round(2, "b", [_v("c1", score=0.20)], {"kind": "edit", "constraint_id": "c1"}),
    ]
    assert p.choose(ws, [_v("c1", score=0.55)], [_d("c1", "wrong_attribute", True)]).kind == "edit"


def test_rank_family_before_score():
    """物体不存在时，即使属性分数更低也要先修 count。"""
    ws = _ws([Constraint("a", Type.ATTRIBUTE, "x", "cat", {"attr": "color", "value": "red"}),
              Constraint("n", Type.COUNT, "y", "cat", {"mode": "exact", "n": 2})])
    ranked = rank_blocking([_v("a", score=0.05), _v("n", score=0.9)], ws.constraints)
    assert ranked[0]["constraint_id"] == "n"


def test_rank_existence_first_within_count():
    ws = _ws([Constraint("c2", Type.COUNT, "exact", "cat", {"mode": "exact", "n": 2}),
              Constraint("c1", Type.COUNT, "exist", "cat", {"mode": "exist", "n": 1})])
    ranked = rank_blocking([_v("c2"), _v("c1")], ws.constraints)
    assert ranked[0]["constraint_id"] == "c1"


def test_rank_violated_before_uncertain():
    ws = _ws([Constraint("c1", Type.ATTRIBUTE, "a", "cat", {"attr": "color", "value": "red"}),
              Constraint("c2", Type.ATTRIBUTE, "b", "dog", {"attr": "color", "value": "red"})])
    ranked = rank_blocking([_v("c1", "uncertain", 0.0), _v("c2", "violated", 0.9)], ws.constraints)
    assert ranked[0]["constraint_id"] == "c2"


def test_action_instruction_template():
    c = Constraint("c1", Type.ACTION, "抱", "cat", {"action": "hold", "object": "ball"})
    a = RulePolicy().choose(_ws([c]), [_v("c1")], [_d("c1", "wrong_action", True)])
    assert a.kind == "edit"
    assert "hold" in a.instruction


def test_random_policy_accepts_when_ok():
    assert RandomPolicy().choose(_ws([]), [_v("c1", "satisfied", 1.0)]).kind == "accept"


def test_falls_back_to_generic_when_lacking_info():
    c = Constraint("c1", Type.ATTRIBUTE, "x", "", {})
    a = RulePolicy().choose(_ws([c]), [_v("c1")], [])
    assert a.kind == "edit"
    assert "Fix the requirement" in a.instruction
