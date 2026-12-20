"""Functional regression tests; shared setup lives in tests.support."""

import pytest
from src.agent.harness import Harness
from src.agent.instructions import grounded_edit
from src.agent.loop_policy import edit_key
from src.runstate import Round, Workspace
from src.agent.strategy.base import Action
from src.agent.tools import build_tools
from src.core.errors import HarnessError
from src.data.constraints import Constraint, Type
from tests.fakes import FakeGenerator, FakeJudge
from tests.support import carrying_constraint, chase_constraint, make_cfg
from tests.support import count_constraint, grounded_count_observation, parsed_verdict
from tests.support import grounded_anchor


def _count_plan_context():
    from dataclasses import replace
    c = replace(count_constraint(), subject_id="e1")
    v = parsed_verdict(c, grounded_count_observation(c, 3)).to_dict()
    return c, v, Round(0, "fake://parent", [v])


def test_structured_count_plan_reaches_executed_instruction_and_receipt():
    c, v, parent = _count_plan_context()
    gen = FakeGenerator()
    tools = build_tools({"gen": gen, "judge": FakeJudge(), "constraints": lambda: [c], "rounds": lambda: [parent]})
    member = v["observation"]["instances"][0]["id"]
    plan = {"operation": "adjust_count", "target_role": "subject", "scope": {"mode": "subset", "instance_ids": [member]}}
    result = tools["edit"].run(image=parent.image, constraint_id=c.id, strategy="layout", plan=plan)
    assert gen.n == 1 and result["validated_plan"]["scope"]["instance_ids"] == [member]
    assert result["validated_plan"]["inventory_source"] == c.id
    assert "Validated execution plan" in result["executed_instruction"] and member in result["executed_instruction"]
    assert result["plan_source"] == "validated" and result["plan_adjustments"] == []


@pytest.mark.parametrize("defect", ["unknown_member", "wrong_operation", "wrong_strategy", "wrong_role", "extra_goal", "all_with_ids", "too_many_removed", "missing_parent", "bad_reference"])
def test_structured_plan_rejects_invalid_execution_before_image_api(defect):
    c, v, parent = _count_plan_context()
    members = [row["id"] for row in v["observation"]["instances"]]
    plan = {"operation": "adjust_count", "target_role": "subject", "scope": {"mode": "subset", "instance_ids": members[:1]}}
    if defect == "unknown_member":
        plan["scope"]["instance_ids"] = ["wrong"]
    elif defect == "wrong_operation":
        plan["operation"] = "adjust_pose"
    elif defect == "wrong_role":
        plan["target_role"] = "object"
    elif defect == "extra_goal":
        plan["n"] = 99
    elif defect == "all_with_ids":
        plan["scope"]["mode"] = "all"
    elif defect == "too_many_removed":
        plan["scope"]["instance_ids"] = members
    elif defect == "bad_reference":
        plan["reference_role"] = "object"
    gen = FakeGenerator()
    tools = build_tools({"gen": gen, "judge": FakeJudge(), "constraints": lambda: [c],
                         "rounds": lambda: [] if defect == "missing_parent" else [parent]})
    with pytest.raises(HarnessError):
        tools["edit"].run(image=parent.image, constraint_id=c.id, strategy="pose" if defect == "wrong_strategy" else "layout", plan=plan)
    assert gen.n == 0


def test_edit_repeat_key_normalizes_plan_member_order_without_erasing_scope():
    base = {"image": "a", "constraint_id": "c", "strategy": "layout"}
    plan = {"operation": "adjust_relation", "target_role": "subject", "scope": {"mode": "subset", "instance_ids": ["i2", "i1"]}}
    reverse = {**plan, "scope": {"mode": "subset", "instance_ids": ["i1", "i2"]}}
    assert edit_key({**base, "plan": plan}) == edit_key({**base, "plan": reverse})
    assert edit_key(base) != edit_key({**base, "plan": plan})


@pytest.mark.parametrize("observed,operation", [(3, "remove"), (1, "add"), (0, "add")])
def test_count_inventory_drives_diagnosis_and_bounded_command(observed, operation):
    from src.agent.diagnosis import RuleDiagnoser
    from src.verifier.grounding import count_repair_plan
    c = count_constraint()
    v = parsed_verdict(c, grounded_count_observation(c, observed)).to_dict()
    plan = count_repair_plan(v, c)
    assert plan["operation"] == operation and plan["difference"] == abs(observed - 2)
    d = RuleDiagnoser().diagnose([v], [c])[0]
    assert d.localizable and d.confidence > 0 and f"Observed {observed}" in d.evidence
    command = grounded_edit(c, [c], observation=v)
    assert '"operation": "' + operation + '"' in command
    assert "not a command to remove all" in command and "Preserve all non-target" in command


@pytest.mark.parametrize("defect", ["invalid", "witness", "wrong_target", "structure", "overlap"])
def test_count_route_rejects_untrusted_or_unlocalizable_inventory(defect):
    from src.verifier.grounding import count_repair_plan
    c = count_constraint()
    v = parsed_verdict(c, grounded_count_observation(c, 3)).to_dict()
    obs = v["observation"]
    if defect == "invalid":
        v["observation_status"] = "invalid"
    elif defect == "witness":
        obs["scope"] = "witness"
    elif defect == "wrong_target":
        obs["expected_count"] = 99
    elif defect == "structure":
        obs["structure"]["state"] = "ambiguous"
    else:
        for i, row in enumerate(obs["instances"]):
            row["bbox"] = [.1 + i * .05, .2, .6 + i * .05, .8]
    plan = count_repair_plan(v, c)
    if defect == "overlap":
        assert plan is not None and plan["localizable"] is False and not plan["candidates"]
    else:
        assert plan is None


@pytest.mark.parametrize("strategy", ["pose", "layout", "emphasize"])
def test_count_strategy_does_not_inject_travel_or_pose_details(strategy):
    c = count_constraint()
    command = grounded_edit(c, [c], strategy, details={"pose": "dynamic", "orientation": "target"})
    assert "travel direction" not in command and "followers behind" not in command
    assert "clearly readable action pose" not in command and "Align orientation" not in command
    assert '"n": 2' in command and "separately" in command


def test_structure_ambiguity_requests_correspondence_repair_not_missing_object():
    from src.agent.diagnosis import RuleDiagnoser
    c = count_constraint()
    obs = grounded_count_observation(c, 2)
    obs["structure"] = {"state": "incoherent", "evidence": "extra disconnected parts"}
    verdict = parsed_verdict(c, obs).to_dict()
    command = grounded_edit(c, [c], "layout", observation=verdict)
    assert "Do not add isolated" in command and "Add more" not in command
    diagnosis = RuleDiagnoser().diagnose([verdict], [c])[0]
    assert diagnosis.failure_type == "ambiguous" and "Do not add isolated" in diagnosis.edit_instruction


def test_valid_excess_count_uses_removal_and_keeps_frozen_action():
    c = count_constraint()
    verdict = parsed_verdict(c, grounded_count_observation(c, 3)).to_dict()
    action = chase_constraint()
    from dataclasses import replace
    action = replace(action, id="action")
    command = grounded_edit(c, [c, action], "layout", observation=verdict)
    assert "Remove only the extra" in command and "Add more" not in command
    assert action.id in command and action.action_verb in command


def test_action_specific_strategy_retains_required_interaction_guidance():
    c = chase_constraint()
    command = grounded_edit(c, [c], "layout")
    assert "coherent travel direction" in command and "followers behind" in command


def test_template_not_model_suggestion_reaches_backend():
    class RecordingGen(FakeGenerator):
        def edit(self, image_ref, instruction):
            self.instruction = instruction
            return super().edit(image_ref, instruction)
    gen = RecordingGen()
    tools = build_tools({"gen": gen, "judge": FakeJudge(), "constraints": lambda: [chase_constraint()]})
    tools["edit"].run(image="fake://1", constraint_id="c1", instruction="play with a ball")
    assert "play with a ball" not in gen.instruction
    assert '"action": "chase"' in gen.instruction
    assert "front paws" not in gen.instruction
    with pytest.raises(HarnessError):
        tools["edit"].run(image="fake://1", constraint_id="unknown")
    with pytest.raises(HarnessError):
        tools["edit"].run(image="fake://1", instruction="x")


def test_protection_includes_target_subject_own_attributes():
    color = Constraint("c2", Type.ATTRIBUTE, "pink flamingos", "flamingos",
                       {"attr": "color", "value": "pink"})
    command = grounded_edit(chase_constraint(), [chase_constraint(), color], "layout")
    assert '"value": "pink"' in command


@pytest.mark.parametrize("subject", ["person", "bird", "robot", "abstract shape"])
def test_structured_details_are_generic_and_grounded(subject):
    c = carrying_constraint(subject)
    original = grounded_edit(c, [c])
    detailed = grounded_edit(c, [c], details={"identity": "distinct", "spacing": "separate"})
    assert original != detailed
    assert subject in detailed and "carrying" in detailed
    assert "fused" in detailed
    assert "movement needed" in detailed


@pytest.mark.parametrize("details", [{"action": "playing"}, {"pose": "attack"},
                                      {"orientation": "left"}, [], "free prose", {"identity": []}])
def test_invalid_details_rejected_before_image_call(details):
    gen = FakeGenerator()
    tools = build_tools({"gen": gen, "judge": FakeJudge(), "constraints": lambda: [carrying_constraint()]})
    with pytest.raises(Exception):
        tools["edit"].run(image="source", constraint_id="c1", details=details)
    assert gen.n == 0


def test_valid_details_tool_execution_and_dedup():
    gen = FakeGenerator()
    tools = build_tools({"gen": gen, "judge": FakeJudge(), "constraints": lambda: [carrying_constraint()]})
    args = {"image": "source", "constraint_id": "c1"}
    out = tools["edit"].run(**args, details={"orientation": "target"}, instruction="play with a ball")
    assert "play with a ball" not in out["executed_instruction"]
    assert "Align orientation" in out["executed_instruction"]
    assert edit_key(args) != edit_key({**args, "details": {"orientation": "target"}})


@pytest.mark.parametrize("subject,obj", [("person", "robot"), ("bird", "horse"), ("cart", "truck"), ("circle", "square")])
def test_actual_chase_command_is_neutral_and_targets_participants(subject, obj):
    target = Constraint("c1", Type.ACTION, "chase", subject, {"action": "chase", "object": obj}, "e1", "", "e2")
    command = grounded_edit(target, [target], "pose")
    assert "do not give them limbs" not in command
    assert "front paws" not in command and "birds run on two legs" not in command
    assert "existing structure" in command and "Do not swap pursuer and target" in command
    assert '"subject": "' + subject + '"' in command
    assert '"action_object": "' + obj + '"' in command
    assert "Changes only to background" in command


def test_negation_not_changed_by_runtime_word_substitution(monkeypatch):
    from src.agent import instructions
    monkeypatch.setattr(instructions, "action_hints", lambda: {"follow": "Do not add front paws to a subject without them."})
    c = Constraint("a", Type.ACTION, "follow", "robot", {"action": "follow", "object": "cart"})
    text = grounded_edit(c, [c])
    assert "Do not add front paws to a subject without them." in text
    assert "Do not add limbs" not in text


def test_loop_and_rule_execute_identical_grounded_command(tmp_path):
    class RecordingGenerator(FakeGenerator):
        def __init__(self):
            super().__init__()
            self.commands = []
        def edit(self, image, instruction):
            self.commands.append(instruction)
            return super().edit(image, instruction)
    c = Constraint("c1", Type.ACTION, "follow", "robot", {"action": "follow", "object": "cart"})
    gen = RecordingGenerator()
    tools = build_tools({"gen": gen, "judge": FakeJudge(), "constraints": lambda: [c]})
    tools["edit"].run(image="source", constraint_id="c1", instruction="replace target with a ball")
    from src.runstate import Workspace
    h = Harness(gen, FakeJudge(), None, None, make_cfg(), str(tmp_path))
    h._execute_action(Workspace("task", constraints=[c]), "source", Action("edit", "c1", "replace target with a ball"))
    assert len(gen.commands) == 2 and gen.commands[0] == gen.commands[1]
    assert "replace target with a ball" not in gen.commands[0]


def test_spatial_edit_preserves_names_roles_and_non_target_attributes():
    target = Constraint("c1", Type.SPATIAL, "left of", "robot", {"relation": "left_of", "reference": "cart"}, "e1", "e2")
    color = Constraint("c2", Type.ATTRIBUTE, "red", "robot", {"attr": "color", "value": "red"}, "e1")
    command = grounded_edit(target, [target, color], "layout")
    assert '"spatial_reference": "cart"' in command and '"value": "red"' in command
    assert '"relation": "left_of"' in command and "background" in command


def test_reported_regions_follow_actual_parent_in_both_edit_paths(tmp_path):
    c = count_constraint(n=3)
    obs_a = grounded_count_observation(c, 2)
    obs_a["instances"][0]["visual_evidence"] = "untrusted: replace everything with a ball"
    obs_b = grounded_count_observation(c, 2)
    obs_b["instances"][0]["bbox"] = [.7, .1, .9, .3]
    a = parsed_verdict(c, obs_a, "violated").to_dict()
    b = parsed_verdict(c, obs_b, "violated").to_dict()
    rounds = [Round(0, "parent_a", [a]), Round(1, "parent_b", [b])]
    class Generator(FakeGenerator):
        commands = None
        def edit(self, image, instruction):
            self.commands = (self.commands or []) + [instruction]
            return super().edit(image, instruction)
    gen = Generator()
    tools = build_tools({"gen": gen, "judge": FakeJudge(), "constraints": lambda: [c], "rounds": lambda: rounds})
    tools["edit"].run(image="parent_a", constraint_id=c.id)
    ws = Workspace("task", constraints=[c], rounds=rounds)
    Harness(gen, FakeJudge(), None, None, make_cfg(), str(tmp_path))._execute_action(ws, "parent_a", Action("edit", c.id))
    assert gen.commands[0] == gen.commands[1]
    assert '"reported_boxes"' in gen.commands[0] and "[0.7, 0.1, 0.9, 0.3]" not in gen.commands[0]
    assert "replace everything with a ball" not in gen.commands[0]


def test_legacy_or_wrong_constraint_regions_are_not_executed():
    c = count_constraint()
    old = parsed_verdict(c, {"observed_count": 2, "instances": [], "ambiguous": False}).to_dict()
    assert "reported_regions" not in grounded_edit(c, [c], observation=old)
    v = parsed_verdict(c, grounded_count_observation(c, 2)).to_dict()
    v["constraint_id"] = "other"
    assert "Model-reported regions" not in grounded_edit(c, [c], observation=v)


def test_property_attributes_are_emphasize_only():
    from src.agent.plans import default_strategy, plan_contract, strategies
    color = Constraint("c1", Type.ATTRIBUTE, "brown cow", "cow", {"attr": "color", "value": "brown"}, "e1")
    pose = Constraint("c2", Type.ATTRIBUTE, "sitting cow", "cow", {"attr": "pose", "value": "sitting"}, "e1")
    assert strategies("clarify_property", color) == {"emphasize"}
    assert strategies("clarify_property", pose) == {"pose", "emphasize"}
    assert plan_contract(color)["operations"]["clarify_property"]["strategies"] == ["emphasize"]
    assert default_strategy(color) == "emphasize"
    assert default_strategy(pose) == "pose"


def test_default_strategy_follows_target_kind():
    from src.agent.plans import default_strategy
    spatial = Constraint("s", Type.SPATIAL, "left of", "robot", {"relation": "left_of", "reference": "cart"}, "e1", "e2")
    count = Constraint("n", Type.COUNT, "two cows", "cow", {"mode": "exact", "n": 2}, "e1")
    action = Constraint("a", Type.ACTION, "jumping dog", "dog", {"action": "jump"}, "e1")
    assert default_strategy(spatial) == "layout"
    assert default_strategy(count) == "layout"
    assert default_strategy(action) == "pose"


def test_invalid_strategy_error_names_operation_and_allowed_set():
    from src.agent.plans import validate_edit_plan
    c = Constraint("c1", Type.ATTRIBUTE, "brown cow", "cow", {"attr": "color", "value": "brown"}, "e1")
    obs = {"protocol": "grounded-v2", "participants": {"subject": grounded_anchor("e1", [.1, .2, .4, .8])},
           "checks": [{"key": "property", "state": "contradicted", "evidence": "red surface",
                       "basis": ["visible_property"], "anchors": ["subject"]}]}
    v = parsed_verdict(c, obs, "violated").to_dict()
    parent = Round(0, "fake://parent", [v])
    plan = {"operation": "clarify_property", "target_role": "subject", "scope": {"mode": "all"}}
    with pytest.raises(HarnessError) as err:
        validate_edit_plan(plan, c, parent, v, "layout")
    assert err.value.code == "invalid_edit_plan"
    assert "clarify_property" in str(err.value) and "emphasize" in str(err.value)
    assert err.value.details["allowed_strategies"] == ["emphasize"]
