"""Functional regression tests; shared setup lives in tests.support."""

import json
import pytest
from src.agent.harness import Harness
from src.data.constraints import freeze
from src.agent.tools import build_tools
from src.core.errors import HarnessError
from src.core.execution import bind_executor
from src.core.ledger import Ledger
from src.data.constraints import Constraint, Type
from src.verifier.state import State, Verdict
from tests.fakes import FakeGenerator, FakeJudge, FakeParser
from tests.support import ScriptedChat, make_cfg, one_count_constraint_list
from tests.support import count_constraint, count_observation, raw_verdict


@pytest.mark.parametrize("invalid_first", [False, True])
def test_member_plan_executes_and_group_is_rechecked_completely(tmp_path, invalid_first):
    from src.verifier.judge import VLMJudge
    from tests.support import grounded_anchor, grounded_count_observation
    count = Constraint("count", Type.COUNT, "two actors", "actor", {"mode": "exact", "n": 2}, "e1")
    action = Constraint("action", Type.ACTION, "jump over", "actor", {"action": "jump", "action_relation": "over", "object": "target"}, "e1", "", "e2")
    class Vision:
        calls = 0
        def vision_json(self, text, image):
            self.calls += 1
            obs = grounded_count_observation(count, 2)
            anchor = grounded_anchor("e1", [.1, .1, .8, .5])
            anchor["members"] = [{"instance_id": row["id"], "checks": [
                {"key": "pose", "state": "supported", "evidence": "airborne posture", "basis": ["visible_pose"], "anchors": ["subject"]},
                {"key": "relation", "state": "contradicted" if self.calls == 1 and i == 1 else "supported",
                 "evidence": "visible crossing configuration", "basis": ["relative_layout"], "anchors": ["subject", "object"]}]}
                for i, row in enumerate(obs["instances"])]
            return {"verdicts": [{"constraint_id": "count", "observation": obs},
                    {"constraint_id": "action", "observation": {"protocol": "grounded-v2", "participants": {
                        "subject": anchor, "object": grounded_anchor("e2", [.3, .6, .6, .9])}}}]}
    plan = {"operation": "adjust_relation", "target_role": "subject", "reference_role": "object",
            "scope": {"mode": "subset", "instance_ids": ["instance_1"]}}
    call = {"tool_calls": [{"name": "edit", "arguments": {"image": "fake://img_1", "constraint_id": "action", "strategy": "layout", "plan": plan}}]}
    script = [call]
    if invalid_first:
        from copy import deepcopy
        bad = deepcopy(call)
        bad["tool_calls"][0]["arguments"]["plan"]["scope"]["instance_ids"] = ["not-on-parent"]
        script.insert(0, bad)
    chat, vision, gen = ScriptedChat(script), Vision(), FakeGenerator()
    ws = Harness(gen, VLMJudge(vision), FakeParser([count, action]), chat,
                 make_cfg(mode="loop", budget=2), str(tmp_path)).run("task", "member_plan")
    assert ws.accepted and gen.n == vision.calls == 2 and chat.calls == 1 + invalid_first
    assert ws.rounds[0].blocking == ["action"] and len(ws.transitions) == 1
    receipt = ws.transitions[0]["action"]
    assert receipt["validated_plan"]["scope"]["instance_ids"] == ["instance_1"]
    assert "jump over" in receipt["executed_instruction"]
    assert "Preserve supported posture" in receipt["executed_instruction"]
    assert len(ws.rounds[-1].verdicts[-1]["observation"]["participants"]["subject"]["members"]) == 2


def test_reused_pose_and_shared_location_inventory_allow_count_edit(tmp_path):
    from src.verifier.judge import VLMJudge
    from tests.support import grounded_count_observation, grounded_anchor
    count = Constraint("count", Type.COUNT, "two targets", "target", {"mode": "exact", "n": 2}, "e2")
    pose = Constraint("pose", Type.ATTRIBUTE, "jumping", "subject", {"attr": "pose", "value": "jumping"}, "e1")
    action = Constraint("action", Type.ACTION, "jump over", "subject", {"action": "jump", "object": "target"}, "e1", "", "e2")
    class Vision:
        calls = 0
        def vision_json(self, text, image):
            self.calls += 1
            obs = grounded_count_observation(count, 3 if self.calls == 1 else 2)
            obs["decision_mode"] = "observe"
            for row in obs["instances"]:
                row["location"] = "same general area"
            anchor = grounded_anchor("e1", [.1, .1, .4, .4])
            return {"verdicts": [{"constraint_id": "count", "observation": obs},
                {"constraint_id": "pose", "observation": {"protocol": "grounded-v2",
                 "participants": {"subject": anchor}, "checks": [{"key": "property", "state": "supported",
                 "evidence": "jumping posture", "basis": ["visible_pose"], "anchors": ["subject"]}]}},
                {"constraint_id": "action", "observation": {"protocol": "grounded-v2",
                 "participants": {"subject": anchor, "object": grounded_anchor("e2", [.1, .6, .8, .9])},
                 "checks": [{"key": "relation", "state": "supported", "evidence": "above target without contact",
                 "basis": ["relative_layout"], "anchors": ["subject", "object"]}]}}]}
    vision, gen = Vision(), FakeGenerator()
    chat = ScriptedChat([{"tool_calls": [{"name": "edit", "arguments": {
        "image": "fake://img_1", "constraint_id": "count", "strategy": "layout"}}]}])
    ws = Harness(gen, VLMJudge(vision), FakeParser([count, pose, action]), chat,
                 make_cfg(mode="loop", budget=2), str(tmp_path)).run("task", "pose_reuse")
    assert ws.accepted and vision.calls == gen.n == 2 and chat.calls == 1
    assert ws.rounds[0].blocking == ["count"] and len(ws.transitions) == 1
    assert next(v for v in ws.rounds[0].verdicts if v["constraint_id"] == "action")["observation"]["pose_source"] == "pose"


@pytest.mark.parametrize("mode,reject_first", [("loop", False), ("rule", False), ("loop", True)])
def test_mixed_report_error_keeps_valid_repair_route_without_false_acceptance(tmp_path, mode, reject_first):
    valid = Constraint("c1", Type.ATTRIBUTE, "red", "object", {"attr": "color", "value": "red"})
    invalid = Constraint("c2", Type.ATTRIBUTE, "shape", "object", {"attr": "shape", "value": "round"})
    class Judge:
        calls = 0
        def verify(self, image, constraints):
            self.calls += 1
            return [Verdict("c1", State.VIO if self.calls == 1 else State.SAT, "wrong color", 0,
                            observation_status="validated"),
                    Verdict("c2", State.UNC, "report malformed", .5,
                            observation_status="invalid", issues=["incomplete_checks"])]
    gen, judge = FakeGenerator(), Judge()
    chat = ScriptedChat([{"tool_calls": [{"name": "edit", "arguments": {
        "image": "fake://img_1", "constraint_id": "c1", "strategy": "emphasize"}}]}])
    if reject_first:
        chat.script.insert(0, {"tool_calls": [{"name": "edit", "arguments": {
            "image": "fake://img_1", "constraint_id": "c2", "strategy": "pose"}}]})
    cfg = make_cfg(mode=mode, budget=2)
    ws = Harness(gen, judge, FakeParser([valid, invalid]), chat, cfg, str(tmp_path)).run("task", "mixed")
    assert not ws.accepted and ws.stop_reason == "observation_invalid"
    assert gen.n == judge.calls == 2
    assert len(ws.transitions) == 1 and ws.transitions[0]["action"]["constraint_id"] == "c1"
    assert [d["constraint_id"] for d in ws.rounds[0].diagnosis] == ["c1"]
    assert ws.rounds[-1].verdicts[1]["issues"] == ["incomplete_checks"]
    if reject_first:
        assert chat.calls == 2
        assert any(x.get("result", {}).get("error") == "unreliable_target_feedback" for x in ws.tool_history)


def test_missing_redundant_metadata_does_not_prevent_a_valid_action_repair(tmp_path):
    from dataclasses import replace
    from src.verifier.judge import VLMJudge
    from tests.support import action_constraint, grounded_anchor, grounded_count_observation, grounded_pursuit_observation
    count = count_constraint("subject", 1)
    action = replace(action_constraint(), id="action")
    spatial = Constraint("space", Type.SPATIAL, "left", "subject", {"relation": "left_of", "reference": "target"})
    class Vision:
        calls = 0
        def vision_json(self, text, image):
            self.calls += 1
            obs = grounded_pursuit_observation(action)
            obs.pop("checks")
            obs.pop("facts")
            obs["decision_mode"] = "facts"
            if self.calls == 1:
                obs["participants"]["object"]["members"][0]["direction"] = "right"
            count_obs = grounded_count_observation(count, 1)
            count_obs["decision_mode"] = "observe"
            return {"verdicts": [{"constraint_id": count.id, "observation": count_obs},
                {"constraint_id": action.id, "observation": obs},
                {"constraint_id": spatial.id, "observation": {"protocol": "grounded-v2", "participants": {
                    "subject": grounded_anchor("subject", [.1, .2, .3, .6]),
                    "reference": grounded_anchor("target", [.6, .2, .8, .6])}, "checks": [
                        {"key": "relation", "state": "supported", "evidence": "subject left of reference",
                         "basis": ["relative_layout"], "anchors": ["subject", "reference"]}]}}]}
    vision, gen = Vision(), FakeGenerator()
    chat = ScriptedChat([{"tool_calls": [{"name": "edit", "arguments": {
        "image": "fake://img_1", "constraint_id": action.id, "strategy": "pose"}}]}])
    ws = Harness(gen, VLMJudge(vision), FakeParser([count, action, spatial]), chat,
                 make_cfg(mode="loop", budget=2), str(tmp_path)).run("task", "metadata")
    assert ws.accepted and ws.stop_reason == "accepted" and gen.n == vision.calls == 2 and chat.calls == 1
    assert ws.rounds[0].blocking == [action.id] and len(ws.transitions) == 1
    first = ws.rounds[0].verdicts
    assert not any(v["issues"] for v in first)
    assert next(v for v in first if v["constraint_id"] == spatial.id)["state_provided"] is False
    assert any(c.get("reason") == "unique_entity_inventory" for v in first for c in v["corrections"])


def test_judge_trace_is_saved_and_reset_between_runs(tmp_path):
    from src.verifier.judge import VLMJudge
    from tests.support import grounded_count_observation
    constraints = one_count_constraint_list()
    class Chat:
        def vision_json(self, text, image):
            return {"verdicts": [raw_verdict(constraints[0], grounded_count_observation(constraints[0], 1))]}
    judge = VLMJudge(Chat())
    h = Harness(FakeGenerator(), judge, FakeParser(constraints), None,
                make_cfg(), str(tmp_path))
    for pid in ("first", "second"):
        ws = h.run("one cat", pid)
        saved = json.loads((tmp_path / f"trajectories/{pid}.json").read_text(encoding="utf-8"))
        assert ws.accepted and len(saved["judge_traces"]) == 1
        trace = saved["judge_traces"][0]
        assert trace["attempts"][0]["response"]["verdicts"][0]["constraint_id"] == "c1"
        assert trace["validation"][0]["category"] == "usable_observation"


def test_failed_binding_diagnostics_saved_without_generating(tmp_path):
    from src.data.parser import Parser
    from tests.support import FakeChat
    chat = FakeChat(objects=[{"label": "robot", "count": 1}],
                    action=[{"type": "action", "subject": "robot", "subject_id": "e1",
                             "params": {"action": "follow", "object": "cart", "object_id": "e1"}}])
    gen = FakeGenerator()
    h = Harness(gen, FakeJudge(), Parser(chat), None, make_cfg(), str(tmp_path))
    ws = h.run("a robot", "diagnostic")
    saved = json.loads((tmp_path / "trajectories/diagnostic.json").read_text(encoding="utf-8"))
    assert ws.stop_reason == "parse_failed" and gen.n == ws.ledger.exec == 0
    assert len(chat.calls) == 4
    assert saved["parse_trace"]["error"]["field"] == "params.object"
    assert saved["parse_trace"]["error"]["actual_label"] == "cart"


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




def test_retired_planner_config_is_rejected():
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
    assert view["建议尝试编辑"] == ["c8"]
    assert view["建议评估替代路线"] == ["c10"]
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


@pytest.mark.parametrize("mode", ["loop", "rule"])
def test_agent_rejects_incomplete_satisfied_vector(tmp_path, mode):
    constraints = one_count_constraint_list() + [Constraint("c2", Type.ATTRIBUTE, "red", "cat")]
    class LossyJudge:
        def verify(self, image, constraints):
            return [Verdict("c1", State.SAT)]
    h = Harness(FakeGenerator(), LossyJudge(), FakeParser(constraints), ScriptedChat([]),
                make_cfg(mode=mode), str(tmp_path))
    ws = h.run("p", mode)
    assert not ws.accepted and ws.stop_reason == "verify_failed"
    assert ws.final_validation["reason"] == "final_image_not_found"


def test_empty_parse_stops_without_image_request(tmp_path):
    class EmptyParser:
        def parse(self, prompt):
            return []
    gen = FakeGenerator()
    h = Harness(gen, FakeJudge(), EmptyParser(), None, make_cfg(), str(tmp_path))
    ws = h.run("p", "p")
    assert gen.n == 0 and ws.stop_reason == "parse_failed" and not ws.accepted


def test_harness_does_not_double_wrap_existing_executor(tmp_path):
    ledger, gen = Ledger(), FakeGenerator()
    executor = bind_executor(gen, ledger, 1)
    h = Harness(executor, FakeJudge(ok_every=1), FakeParser(one_count_constraint_list()), None,
                make_cfg(budget=1), str(tmp_path), ledger=ledger)
    ws = h.run("p", "p")
    assert ws.accepted and gen.n == ledger.exec == 1 and h.gen is executor


def test_rule_last_image_is_verified_and_actions_are_post_action(tmp_path):
    h = Harness(FakeGenerator(), FakeJudge(ok_every=999), FakeParser(), None,
                make_cfg(budget=3, max_rounds=3), str(tmp_path))
    ws = h.run("task", "offline")
    assert len(ws.rounds) == 3 and len(ws.transitions) == 2
    assert ws.rounds[0].action["kind"] == "initial"
    assert ws.rounds[-1].image == "fake://img_3"
    assert all(t["status"] == "verified" and t["before"] and t["after"] for t in ws.transitions)
    assert all(t["input_image"] != t["output_image"] for t in ws.transitions)


def test_old_corrupted_bindings_rejected_at_freeze_and_edit_before_backend():
    bad = Constraint("c1", Type.ACTION, "readable text cannot repair bad bindings", "e1",
                     {"action": "chase", "object": "e2"}, "e4", "", "e5")
    with pytest.raises(ValueError, match="unresolved"):
        freeze([bad])
    gen = FakeGenerator()
    tool = build_tools({"gen": gen, "judge": FakeJudge(), "constraints": lambda: [bad]})["edit"]
    with pytest.raises(HarnessError) as exc:
        tool.run(image="source", constraint_id="c1")
    assert exc.value.code == "invalid_entity_binding" and gen.n == 0


def test_bad_parser_bindings_stop_before_initial_generation(tmp_path):
    from tests.fakes import FakeParser
    bad = Constraint("c1", Type.ACTION, "follow", "e1", {"action": "follow", "object": "e2"}, "e4", "", "e5")
    gen = FakeGenerator()
    h = Harness(gen, FakeJudge(), FakeParser([bad]), None, make_cfg(), str(tmp_path))
    ws = h.run("task", "bad_binding")
    assert gen.n == 0 and ws.ledger.exec == 0 and ws.stop_reason == "parse_failed"


@pytest.mark.parametrize("mode", ["loop", "rule"])
def test_invalid_live_protocol_stops_without_image_repair_or_rejudgment(tmp_path, mode):
    from src.verifier.judge import VLMJudge
    c = count_constraint()
    class Vision:
        calls = 0
        def vision_json(self, text, image):
            self.calls += 1
            return {"verdicts": [raw_verdict(c, count_observation(2))]}
    gen, vision, decisions = FakeGenerator(), Vision(), ScriptedChat([])
    ws = Harness(gen, VLMJudge(vision), FakeParser([c]), decisions if mode == "loop" else None,
                 make_cfg(mode=mode, budget=4), str(tmp_path)).run("task", "bad_protocol")
    assert ws.stop_reason == "observation_invalid" and not ws.accepted
    assert gen.n == ws.ledger.exec == vision.calls == 1 and decisions.calls == 0


@pytest.mark.parametrize("next_step", ["stop", "recover", "repeat_invalid"])
def test_later_invalid_protocol_restores_prior_candidate_and_is_bounded(tmp_path, next_step):
    from src.verifier.judge import VLMJudge
    from tests.support import action_constraint, grounded_pursuit_observation
    c = action_constraint()
    class Vision:
        calls = 0
        def vision_json(self, text, image):
            self.calls += 1
            if self.calls == 1:
                obs = grounded_pursuit_observation(c)
                obs["facts"]["object_direction"] = "right"
                obs["participants"]["object"]["members"][0]["direction"] = "right"
                obs["checks"][-1]["state"] = "contradicted"
                return {"verdicts": [raw_verdict(c, obs, "violated")]}
            if self.calls == 3 and next_step == "recover":
                return {"verdicts": [raw_verdict(c, grounded_pursuit_observation(c), "satisfied")]}
            return {"verdicts": [raw_verdict(c, count_observation(1))]}
    chat = ScriptedChat([{"tool_calls": [{"name": "edit", "arguments": {"image": "fake://img_1", "constraint_id": c.id}}]}])
    if next_step != "stop":
        chat = ScriptedChat([
            {"tool_calls": [{"name": "edit", "arguments": {"image": "fake://img_1", "constraint_id": c.id}}]},
            {"tool_calls": [{"name": "edit", "arguments": {"image": "fake://img_1", "constraint_id": c.id, "strategy": "layout"}}]},
        ])
    gen, vision = FakeGenerator(), Vision()
    ws = Harness(gen, VLMJudge(vision), FakeParser([c]), chat,
                 make_cfg(mode="loop", budget=4), str(tmp_path)).run("task", "later_protocol")
    expected = {"stop": "model_finished", "recover": "accepted", "repeat_invalid": "observation_invalid"}
    assert ws.stop_reason == expected[next_step]
    assert ws.final_image == ("fake://img_3" if next_step == "recover" else "fake://img_1")
    assert ws.current_feedback["image"] == ws.final_image
    assert gen.n == vision.calls == (2 if next_step == "stop" else 3) and chat.calls == 2
    assert ws.rounds[1].verified is False
    assert any(event["event"] == "candidate_recovered" for event in ws.ledger.events)
