"""Functional regression tests; shared setup lives in tests.support."""

from src.agent.diagnosis import Diagnosis
from src.agent.runstate import Round, Workspace
from src.agent.strategy import RandomPolicy, RulePolicy
from src.agent.strategy.base import rank_blocking
from src.agent.strategy.rule import RulePolicy
from src.data.constraints import Constraint, Type
from tests.support import carrying_constraint, legacy_verdict


def _ws(constraints, budget=8):
    ws = Workspace("p")
    ws.constraints = constraints
    ws.budget = budget
    return ws


def _v(cid, state="violated", score=0.0, evidence=""):
    return {"constraint_id": cid, "state": state, "evidence": evidence,
            "score": score, "region": ""}


def _d(cid, failure="wrong_attribute", localizable=True):
    return Diagnosis(cid, failure, localizable, "", "r")


def _attr(cid="c1", value="red"):
    return Constraint(cid, Type.ATTRIBUTE, value, "cat", {"attr": "color", "value": value})


def _exist(cid, subj):
    return Constraint(cid, Type.COUNT, f"exist {subj}", subj, {"mode": "exist", "n": 1})


def test_accept_when_all_satisfied():
    assert RulePolicy().choose(_ws([]), [_v("c1", "satisfied", 1.0)], []).kind == "accept"


def test_attribute_goes_edit_with_template():
    a = RulePolicy().choose(_ws([_attr()]), [_v("c1")], [_d("c1")])
    assert a.kind == "edit"
    assert "Change the cat so that it is red" in a.instruction
    assert "Keep the existing subjects" in a.instruction


def test_spatial_goes_edit_first():
    """空间关系不再无条件重采样，先试一次编辑。"""
    c = Constraint("c1", Type.SPATIAL, "在左边", "cat",
                   {"relation": "left_of", "reference": "dog"})
    a = RulePolicy().choose(_ws([c]), [_v("c1")], [_d("c1", "wrong_relation", False)])
    assert a.kind == "edit"


def test_not_localizable_still_edits_first():
    """不可局部修也要先试一次，失败后由 ③ 兜住。"""
    a = RulePolicy().choose(_ws([_attr()]), [_v("c1")], [_d("c1", "occluded", False)])
    assert a.kind == "edit"


def test_action_instruction_template():
    c = Constraint("c1", Type.ACTION, "抱", "cat", {"action": "hold", "object": "ball"})
    a = RulePolicy().choose(_ws([c]), [_v("c1")], [_d("c1", "wrong_action", True)])
    assert a.kind == "edit" and "ball" in a.instruction


def test_falls_back_to_generic_when_lacking_info():
    c = Constraint("c1", Type.ATTRIBUTE, "x", "", {})
    a = RulePolicy().choose(_ws([c]), [_v("c1")], [])
    assert a.kind == "edit" and "Fix the requirement" in a.instruction


def test_picks_non_count_target_first():
    """有 count 阻塞但还有别的可改项时，先改依赖已满足的那条。"""
    ws = _ws([_exist("e1", "cat"), _attr("c1")])
    vs = [_v("e1", "satisfied", 1.0), _v("c1")]
    ranked = rank_blocking(vs, ws.constraints)
    cmap = {c.id: c for c in ws.constraints}
    assert RulePolicy()._pick_target(ws, ranked, cmap)["constraint_id"] == "c1"


def test_resample_when_blocking_exceeds_budget():
    """① 修不完：阻塞条数 > 剩余预算。"""
    cons = [_attr(f"c{i}") for i in range(5)]
    vs = [_v(c.id) for c in cons]
    ws = _ws(cons, budget=3)
    ws.ledger.add_exec()
    ws.ledger.add_exec()
    ws.ledger.add_exec()
    ws.ledger.add_exec()
    ws.ledger.add_exec()
    a = RulePolicy().choose(ws, vs, [])
    assert a.kind == "resample"
    assert "修不完" in a.reason or "来不及" in a.reason


def test_resample_when_coverage_too_low():
    """② 底图太差：覆盖率 < 30% 且不止一条待修。"""
    cons = [_attr(f"c{i}") for i in range(10)]
    vs = [_v("c0", "satisfied", 1.0), _v("c1", "satisfied", 1.0)] + \
         [_v(f"c{i}") for i in range(2, 10)]
    a = RulePolicy().choose(_ws(cons, budget=20), vs, [])
    assert a.kind == "resample"
    assert "底图太差" in a.reason


def test_no_coverage_resample_when_single_blocker():
    """只剩一条待修时，就算覆盖率低也继续 edit。"""
    cons = [_attr(f"c{i}") for i in range(10)]
    vs = [_v(f"c{i}", "satisfied", 1.0) for i in range(9)] + [_v("c9")]
    a = RulePolicy().choose(_ws(cons, budget=8), vs, [_d("c9")])
    assert a.kind == "edit"


def test_resample_after_repeated_failure():
    """③ 改不动：同一约束 edit 到上限且分数无提升。"""
    p = RulePolicy(max_repair=2)
    ws = _ws([_attr()])
    ws.rounds = [
        Round(1, "a", [_v("c1", score=0.2)], {"kind": "edit", "constraint_id": "c1"}),
        Round(2, "b", [_v("c1", score=0.2)], {"kind": "edit", "constraint_id": "c1"}),
    ]
    a = p.choose(ws, [_v("c1", score=0.2)], [_d("c1")])
    assert a.kind == "resample" and "无提升" in a.reason


def test_stays_edit_when_improving():
    p = RulePolicy(max_repair=2)
    ws = _ws([_attr()])
    ws.rounds = [
        Round(1, "a", [_v("c1", score=0.10)], {"kind": "edit", "constraint_id": "c1"}),
        Round(2, "b", [_v("c1", score=0.20)], {"kind": "edit", "constraint_id": "c1"}),
    ]
    assert p.choose(ws, [_v("c1", score=0.55)], [_d("c1")]).kind == "edit"


def test_resample_when_count_exceeds():
    """④ 数量过多：删除实例会破坏其它约束。"""
    c = Constraint("c1", Type.COUNT, "how many", "cat", {"mode": "exact", "n": 3})
    a = RulePolicy().choose(_ws([c]), [_v("c1", evidence="图中多了 2 只")],
                            [_d("c1", "wrong_count", True)])
    assert a.kind == "resample"
    assert "数量过多" in a.reason


def test_count_deficit_goes_edit():
    c = Constraint("c1", Type.COUNT, "how many", "cat", {"mode": "exact", "n": 3})
    a = RulePolicy().choose(_ws([c]), [_v("c1", evidence="只看到 1 只")],
                            [_d("c1", "missing_object", True)])
    assert a.kind == "edit"


def test_rank_family_before_score():
    ws = _ws([_attr("a"), Constraint("n", Type.COUNT, "y", "cat",
                                     {"mode": "exact", "n": 2})])
    ranked = rank_blocking([_v("a", score=0.05), _v("n", score=0.9)], ws.constraints)
    assert ranked[0]["constraint_id"] == "n"


def test_rank_existence_first_within_count():
    ws = _ws([Constraint("c2", Type.COUNT, "exact", "cat", {"mode": "exact", "n": 2}),
              _exist("c1", "cat")])
    ranked = rank_blocking([_v("c2"), _v("c1")], ws.constraints)
    assert ranked[0]["constraint_id"] == "c1"


def test_rank_violated_before_uncertain():
    ws = _ws([_attr("c1"), _attr("c2")])
    ranked = rank_blocking([_v("c1", "uncertain", 0.0), _v("c2", "violated", 0.9)],
                           ws.constraints)
    assert ranked[0]["constraint_id"] == "c2"


def test_random_policy_accepts_when_ok():
    assert RandomPolicy().choose(_ws([]), [_v("c1", "satisfied", 1.0)]).kind == "accept"


def test_edit_count_resets_after_resample():
    """换底图后，旧图上的编辑失败不该算数。"""
    p = RulePolicy(max_repair=2)
    ws = _ws([_attr()])
    ws.rounds = [
        Round(1, "a", [_v("c1", score=0.2)], {"kind": "edit", "constraint_id": "c1"}),
        Round(2, "b", [_v("c1", score=0.2)], {"kind": "edit", "constraint_id": "c1"}),
        Round(3, "c", [_v("c1", score=0.0)], {"kind": "resample", "constraint_id": "c1"}),
    ]
    a = p.choose(ws, [_v("c1", score=0.0)], [_d("c1")])
    assert a.kind == "edit", "换图后应该重新给编辑机会"


def test_no_endless_resample():
    """连续 resample 到上限后，不再重采样。"""
    p = RulePolicy(max_repair=2, max_resample=2)
    ws = _ws([_attr()])
    ws.rounds = [
        Round(1, "a", [_v("c1", score=0.2)], {"kind": "edit", "constraint_id": "c1"}),
        Round(2, "b", [_v("c1", score=0.2)], {"kind": "edit", "constraint_id": "c1"}),
        Round(3, "c", [_v("c1", score=0.2)], {"kind": "resample", "constraint_id": "c1"}),
        Round(4, "d", [_v("c1", score=0.2)], {"kind": "resample", "constraint_id": "c1"}),
    ]
    a = p.choose(ws, [_v("c1", score=0.2)], [_d("c1")])
    assert a.kind == "edit", f"重采样次数到顶后应回到 edit，实际 {a.kind}"


def test_prefers_untried_target():
    """同一张图上，优先改还没试过的目标。"""
    p = RulePolicy()
    ws = _ws([_attr("c1"), _attr("c2")])
    ws.rounds = [Round(1, "a", [_v("c1"), _v("c2")],
                       {"kind": "edit", "constraint_id": "c1"})]
    vs = [_v("c1"), _v("c2")]
    ranked = rank_blocking(vs, ws.constraints)
    cmap = {c.id: c for c in ws.constraints}
    assert p._pick_target(ws, ranked, cmap)["constraint_id"] == "c2"


def test_latest_resample_failure_not_hidden_by_old_gain():
    ws = Workspace("task")
    ws.transitions = [dict(action={"kind": "resample"}, status="verified", before=[legacy_verdict()],
                           after=[legacy_verdict("satisfied")]),
                      dict(action={"kind": "resample"}, status="verified", before=[legacy_verdict()], after=[legacy_verdict()])]
    assert RulePolicy._resample_useless(ws)


def test_new_resample_clears_old_edit_stagnation():
    ws = Workspace("task", constraints=[carrying_constraint()])
    ws.rounds = [Round(0, "a", [legacy_verdict()]),
                 Round(1, "b", [legacy_verdict()], {"kind": "edit", "constraint_id": "c1"}),
                 Round(2, "c", [legacy_verdict()], {"kind": "edit", "constraint_id": "c1"}),
                 Round(3, "d", [legacy_verdict()], {"kind": "resample"})]
    ws.transitions = [{"action": {"kind": "edit", "constraint_id": "c1"}, "before": [legacy_verdict()],
                       "after": [legacy_verdict()], "status": "verified"}] * 2
    assert not RulePolicy()._stuck(ws, legacy_verdict())
