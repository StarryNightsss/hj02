import json

from src.agent.harness import Harness
from tests.fakes import FakeParser
from tests.fakes import FakeGenerator
from tests.fakes import FakeJudge
from tests.conftest import make_cfg


def test_harness_accepts(tmp_path):
    h = Harness(FakeGenerator(), FakeJudge(ok_every=3), FakeParser(), None, make_cfg(), str(tmp_path))
    ws = h.run("一只猫", "p1")
    assert ws.accepted
    assert ws.stop_reason == "accepted"
    traj = json.loads((tmp_path / "trajectories" / "p1.json").read_text(encoding="utf-8"))
    assert traj["config"]["budget"] == 8
    assert traj["stop_reason"] == "accepted"
    assert traj["rounds"][-1]["blocking"] == []


def test_harness_budget_exhausted(tmp_path):
    h = Harness(FakeGenerator(), FakeJudge(ok_every=999), FakeParser(), None,
                make_cfg(budget=8, max_rounds=8), str(tmp_path))
    ws = h.run("一只猫", "p2")
    assert not ws.accepted
    assert ws.stop_reason == "budget_exhausted"
    assert ws.ledger.exec == 8
    assert ws.final_image


def test_best_round_falls_back_to_best_partial(tmp_path):
    h = Harness(FakeGenerator(), FakeJudge(ok_every=999), FakeParser(), None,
                make_cfg(budget=8, max_rounds=8), str(tmp_path))
    ws = h.run("一只猫", "p3")
    assert ws.final_image == "fake://img_1"   # 首轮最早，平手取早


def test_rounds_carry_blocking_and_reason(tmp_path):
    h = Harness(FakeGenerator(), FakeJudge(ok_every=999), FakeParser(), None,
                make_cfg(budget=8, max_rounds=8), str(tmp_path))
    ws = h.run("一只猫", "p4")
    r = ws.rounds[0]
    assert r.blocking == ["c1"]
    assert r.diagnosis
    assert r.reason


def test_validate_final_rejects_on_parity_mismatch(tmp_path):
    class LossyJudge(FakeJudge):
        def verify(self, image_ref, constraints):
            return super().verify(image_ref, constraints)[:0]

    h = Harness(FakeGenerator(), LossyJudge(ok_every=1), FakeParser(), None,
                make_cfg(budget=4, max_rounds=4), str(tmp_path))
    ws = h.run("一只猫", "p5")
    assert not ws.accepted
    assert ws.stop_reason == "verify_failed"


def test_error_isolated_and_trajectory_saved(tmp_path):
    class BoomGenerator(FakeGenerator):
        def generate(self, prompt):
            raise RuntimeError("upstream 500")

    h = Harness(BoomGenerator(), FakeJudge(ok_every=3), FakeParser(), None,
                make_cfg(), str(tmp_path))
    ws = h.run("一只猫", "p6")
    assert ws.stop_reason == "generate_failed"
    assert any("upstream 500" in e for e in ws.errors)
    assert (tmp_path / "trajectories" / "p6.json").exists()


def test_edit_instruction_gets_preserve_clause(tmp_path):
    seen = {}

    class RecGen(FakeGenerator):
        def edit(self, image_ref, instruction):
            seen["instruction"] = instruction
            return super().edit(image_ref, instruction)

    h = Harness(RecGen(), FakeJudge(ok_every=999), FakeParser(), None,
                make_cfg(budget=4, max_rounds=4), str(tmp_path))
    ws = h.run("一只猫", "p7")
    assert any(r.action.get("kind") == "edit" for r in ws.rounds)
    assert "Keep the existing subjects" in seen["instruction"]


def test_rewrite_stats_recorded(tmp_path):
    h = Harness(FakeGenerator(), FakeJudge(ok_every=999), FakeParser(), None,
                make_cfg(budget=6, max_rounds=6), str(tmp_path))
    ws = h.run("一只猫", "p8")
    assert ws.rewrite_stats


def test_planner_requires_chat():
    try:
        Harness(FakeGenerator(), FakeJudge(), FakeParser(), None,
                make_cfg(ablation={"planner": True}), "outputs/runs/_tmp")
    except ValueError:
        return
    raise AssertionError("planner=true + chat=None 应当在构造期报错")


def test_no_diagnose_ablation(tmp_path):
    h = Harness(FakeGenerator(), FakeJudge(ok_every=999), FakeParser(), None,
                make_cfg(budget=4, max_rounds=4, ablation={"no_diagnose": True}), str(tmp_path))
    ws = h.run("一只猫", "p9")
    assert all(not r.diagnosis for r in ws.rounds)

def test_diagnosis_view_translates_localizable():
    """诊断必须翻成模型能照做的建议，不能只丢一个 bool。"""
    from src.agent.harness import _diagnosis_view
    from src.agent.diagnosis import Diagnosis

    diags = [
        Diagnosis("c8", "wrong_relation", True, "Move the raccoons above the umbrellas."),
        Diagnosis("c10", "wrong_action", False, "", "静态石雕"),
    ]
    view = _diagnosis_view(diags)
    assert view["可改"] == ["c8"]
    assert view["不可改"] == ["c10"]
    fixable = next(d for d in view["逐条"] if d["constraint_id"] == "c8")
    hopeless = next(d for d in view["逐条"] if d["constraint_id"] == "c10")
    assert "edit" in fixable["下一步"]
    assert "不要再用 edit" in hopeless["下一步"]
    assert "generate" in hopeless["下一步"]


def test_generate_quota_relaxes_when_unlocalizable():
    from src.agent.loop_policy import LoopPolicy
    p = LoopPolicy(action_budget=7)
    assert p.generate_quota() == 1
    p.observe(0.9, 1, unlocalizable=1)
    assert p.generate_quota() == 2


def test_count_templates_differ_by_mode():
    """exist 与 exact 的指令不能混用。"""
    from src.agent import instructions as ins
    from src.data.constraints import Constraint, Type

    exist = Constraint("c1", Type.COUNT, "t", "raccoon", {"mode": "exist", "n": 1})
    exact = Constraint("c2", Type.COUNT, "t", "raccoon", {"mode": "exact", "n": 6})
    s_exist, s_exact = ins.add_object(exist), ins.add_object(exact)
    assert "at least one" in s_exist
    assert "exactly 6" in s_exact
    assert "already in the image" in s_exact
    assert s_exist != s_exact
