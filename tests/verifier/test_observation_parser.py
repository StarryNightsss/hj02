"""Functional regression tests; shared setup lives in tests.support."""

from copy import deepcopy
import pytest
from src.data.constraints import Constraint, Type
from src.verifier.judge import build_prompt, parse_output
from src.verifier.state import State, Verdict
from src.verifier.vector import SatisfactionVector
from tests.support import action_constraint, check_observation, count_constraint, count_observation, existence_constraint, parsed_verdict, raw_verdict, witness_observation
from tests.support import grounded_count_observation, grounded_pursuit_observation


def _attribute_without_state():
    from tests.support import grounded_anchor
    c = Constraint("attr", Type.ATTRIBUTE, "red", "object", {"attr": "color", "value": "red"}, "e1")
    observation = {"protocol": "grounded-v2", "participants": {"subject": grounded_anchor("e1", [.1, .2, .4, .7])},
                   "checks": [{"key": "property", "state": "supported", "evidence": "visible surface color",
                               "basis": ["visible_property"], "anchors": ["subject"]}]}
    return c, {"constraint_id": c.id, "observation": observation}


@pytest.mark.parametrize("check_state,expected", [("supported", State.SAT),
    ("contradicted", State.VIO), ("unclear", State.UNC)])
def test_redundant_facts_tag_keeps_actual_attribute_judgment(check_state, expected):
    c, row = _attribute_without_state()
    row["observation"]["decision_mode"] = "facts"
    row["observation"]["checks"][0]["state"] = check_state
    original = deepcopy(row)
    v = parse_output({"verdicts": [row]}, [c], True)[0]
    assert v.state == expected
    assert "decision_mode" not in v.observation
    assert any(x.get("reason") == "redundant_mode_on_check_report" for x in v.corrections)
    assert row == original


@pytest.mark.parametrize("problem", ["facts", "wrong_binding", "missing_checks"])
def test_facts_tag_does_not_hide_invalid_attribute_evidence(problem):
    c, row = _attribute_without_state()
    obs = row["observation"]
    obs["decision_mode"] = "facts"
    if problem == "facts":
        obs["facts"] = {"subject_direction": "left"}
    elif problem == "wrong_binding":
        obs["participants"]["subject"]["entity"] = "wrong"
    else:
        del obs["checks"]
    v = parse_output({"verdicts": [row]}, [c], True)[0]
    assert v.state is State.UNC and v.observation_status == "invalid"
    assert not any(x.get("reason") == "redundant_mode_on_check_report" for x in v.corrections)


def test_object_free_action_does_not_require_an_invented_relation():
    cs, raw = _pose_reuse_pair()
    c = Constraint("action", Type.ACTION, "jump", "subject", {"action": "jump", "action_relation": None}, "e1")
    obs = raw["verdicts"][0]["observation"]
    obs["checks"][0]["key"] = "pose"
    v = parse_output({"verdicts": [{"constraint_id": "action", "observation": obs}]}, [c], True)[0]
    assert v.state is State.SAT and not v.issues
    assert {x["key"] for x in v.observation["checks"]} == {"pose", "roles"}


def test_action_relation_with_missing_object_is_not_object_free_success():
    _, raw = _pose_reuse_pair()
    c = Constraint("action", Type.ACTION, "jump over", "subject", {"action": "jump", "action_relation": "over"}, "e1")
    obs = raw["verdicts"][0]["observation"]
    obs["checks"][0]["key"] = "pose"
    v = parse_output({"verdicts": [{"constraint_id": "action", "observation": obs}]}, [c], True)[0]
    assert v.state is State.UNC and "missing_action_relation_object" in v.issues


@pytest.mark.parametrize("evidence,conflict", [("故不满足behind定义；实际应为above", True),
    ("The relation does not satisfy the target", True), ("没有接触，跃过不需要接触", False),
    ("No contact is required; posture is clearly airborne", False)])
def test_explicit_check_judgment_conflict_is_not_visual_success(evidence, conflict):
    c, row = _attribute_without_state()
    row["observation"]["checks"][0]["evidence"] = evidence
    v = parse_output({"verdicts": [row]}, [c], True)[0]
    assert ("check_evidence_conflict" in v.issues) is conflict
    assert v.state is (State.UNC if conflict else State.SAT)


def _member_action_case(states=("supported", "supported")):
    from tests.support import grounded_anchor
    count = Constraint("count", Type.COUNT, "two subjects", "subject", {"mode": "exact", "n": 2}, "e1")
    action = Constraint("action", Type.ACTION, "jump over", "subject", {"action": "jump", "action_relation": "over", "object": "target"}, "e1", "", "e2")
    members = [{"instance_id": f"i{i}", "checks": [
        {"key": "pose", "state": "supported", "evidence": "airborne posture", "basis": ["visible_pose"], "anchors": ["subject"]},
        {"key": "relation", "state": state, "evidence": "reported relative crossing geometry", "basis": ["relative_layout"], "anchors": ["subject", "object"]}]}
        for i, state in enumerate(states, 1)]
    anchor = grounded_anchor("e1", [.1, .1, .8, .4])
    anchor["members"] = members
    obs = {"protocol": "grounded-v2", "participants": {"subject": anchor,
            "object": grounded_anchor("e2", [.3, .6, .7, .9])}}
    inventory = grounded_count_observation(count, 2)
    for i, row in enumerate(inventory["instances"], 1):
        row["id"] = f"i{i}"
    raw = {"verdicts": [{"constraint_id": "count", "observation": inventory},
                        {"constraint_id": "action", "observation": obs}]}
    return [count, action], raw


@pytest.mark.parametrize("states,expected", [(("supported", "supported"), State.SAT),
    (("supported", "contradicted"), State.VIO), (("supported", "unclear"), State.UNC)])
def test_group_action_requires_all_reported_members(states, expected):
    cs, raw = _member_action_case(states)
    v = parse_output(raw, cs, True)[1]
    assert v.state is expected and not v.issues
    assert v.observation["participants"]["subject"]["count_source"] == "count"


def test_object_free_group_uses_member_pose_without_relation_padding():
    from dataclasses import replace
    cs, raw = _member_action_case()
    cs[1] = replace(cs[1], params={"action": "jump", "action_relation": None}, object_id="")
    obs = raw["verdicts"][1]["observation"]
    obs["participants"].pop("object")
    for m in obs["participants"]["subject"]["members"]:
        m["checks"] = [c for c in m["checks"] if c["key"] == "pose"]
    v = parse_output(raw, cs, True)[1]
    assert v.state is State.SAT and not v.issues
    assert {c["key"] for c in v.observation["checks"]} == {"roles", "pose"}


@pytest.mark.parametrize("defect", ["missing", "duplicate", "unknown_id", "partial", "bad_basis", "summary_conflict"])
def test_group_action_cannot_upgrade_incomplete_or_conflicting_members(defect):
    cs, raw = _member_action_case()
    obs = raw["verdicts"][1]["observation"]
    members = obs["participants"]["subject"]["members"]
    if defect == "missing":
        obs["participants"]["subject"].pop("members")
        obs["checks"] = deepcopy(members[0]["checks"])
    elif defect == "duplicate":
        members[1]["instance_id"] = "i1"
    elif defect == "unknown_id":
        members[1]["instance_id"] = "other"
    elif defect == "partial":
        members.pop()
    elif defect == "bad_basis":
        members[0]["checks"][0]["basis"] = ["temporal_change"]
    else:
        obs["checks"] = [{**deepcopy(members[0]["checks"][1]), "state": "contradicted"}]
    v = parse_output(raw, cs, True)[1]
    assert v.state is State.UNC and v.issues


def test_member_progress_can_improve_without_whole_group_acceptance():
    from src.verifier.observation import target_change
    cs, raw = _member_action_case(("contradicted", "contradicted"))
    before = parse_output(raw, cs, True)[1].to_dict()
    cs, raw = _member_action_case(("supported", "contradicted"))
    after = parse_output(raw, cs, True)[1].to_dict()
    assert after["state"] == "violated" and target_change(before, after)["improved"]
    assert target_change(after, before)["regressed"]


@pytest.mark.parametrize("defect", ["none", "duplicate_id", "duplicate_box", "empty_location", "count_mismatch", "legacy"])
def test_shared_location_text_does_not_replace_grounded_instance_identity(defect):
    c = count_constraint()
    obs = grounded_count_observation(c, 3)
    for row in obs["instances"]:
        row["location"] = "same general area"
    if defect == "duplicate_id":
        obs["instances"][1]["id"] = obs["instances"][0]["id"]
    elif defect == "duplicate_box":
        obs["instances"][1]["bbox"] = obs["instances"][0]["bbox"]
    elif defect == "empty_location":
        obs["instances"][0]["location"] = ""
    elif defect == "count_mismatch":
        obs["observed_count"] = 4
    elif defect == "legacy":
        obs["protocol"] = "grounded-v1"
    v = parsed_verdict(c, obs)
    if defect == "none":
        assert v.state is State.VIO and not v.issues and v.observation_status == "validated"
    else:
        assert v.state is State.UNC and v.issues


def _pose_reuse_pair():
    from tests.support import grounded_anchor
    pose = Constraint("pose", Type.ATTRIBUTE, "jumping", "subject", {"attr": "pose", "value": "jumping"}, "e1")
    action = Constraint("action", Type.ACTION, "jump over", "subject", {"action": "jump", "object": "target"}, "e1", "", "e2")
    anchor = grounded_anchor("e1", [.1, .1, .4, .4])
    prop = {"protocol": "grounded-v2", "participants": {"subject": deepcopy(anchor)}, "checks": [
        {"key": "property", "state": "supported", "evidence": "airborne jumping posture",
         "basis": ["visible_pose"], "anchors": ["subject"]}]}
    obs = {"protocol": "grounded-v2", "participants": {"subject": deepcopy(anchor),
        "object": grounded_anchor("e2", [.2, .6, .8, .9])}, "checks": [
        {"key": "relation", "state": "supported", "evidence": "above target without contact",
         "basis": ["relative_layout"], "anchors": ["subject", "object"]}]}
    return [pose, action], {"verdicts": [{"constraint_id": "pose", "observation": prop},
                                         {"constraint_id": "action", "observation": obs}]}


@pytest.mark.parametrize("reverse", [False, True])
def test_missing_action_pose_reuses_unique_checked_property_without_mutating_raw(reverse):
    cs, raw = _pose_reuse_pair()
    if reverse:
        raw["verdicts"].reverse()
    before = deepcopy(raw)
    v = next(v for v in parse_output(raw, cs, True) if v.constraint_id == "action")
    assert v.state is State.SAT and not v.issues and raw == before
    assert v.observation["pose_source"] == "pose"
    assert any(x.get("reason") == "validated_same_image_pose_property" for x in v.corrections)
    assert {x["key"] for x in v.observation["checks"]} == {"roles", "pose", "relation"}


@pytest.mark.parametrize("defect", ["wrong_entity", "wrong_semantics", "different_box", "missing_source", "bad_source", "bad_reference", "unclear_source", "negative_source", "multiple_sources", "missing_relation", "explicit_pose", "explicit_uncertain", "explicit_negative", "legacy_source"])
def test_pose_reuse_preserves_strict_source_and_target_boundaries(defect):
    from dataclasses import replace
    cs, raw = _pose_reuse_pair()
    source, target = raw["verdicts"]
    if defect == "wrong_entity":
        cs[0] = replace(cs[0], subject_id="other")
        source["observation"]["participants"]["subject"]["entity"] = "other"
    elif defect == "wrong_semantics":
        cs[0] = replace(cs[0], params={"attr": "pose", "value": "sitting"})
    elif defect == "different_box":
        source["observation"]["participants"]["subject"]["bbox"] = [.5, .1, .9, .4]
    elif defect == "missing_source":
        raw["verdicts"].remove(source)
    elif defect == "bad_source":
        source["observation"]["checks"][0]["anchors"] = ["unknown"]
    elif defect == "bad_reference":
        source["observation"]["participants"]["subject"].update(count_source="unknown", instance_ids=["i1"])
    elif defect in {"unclear_source", "negative_source"}:
        source["observation"]["checks"][0]["state"] = "unclear" if defect == "unclear_source" else "contradicted"
    elif defect == "multiple_sources":
        cs.append(replace(cs[0], id="pose2"))
        raw["verdicts"].append({**deepcopy(source), "constraint_id": "pose2"})
    elif defect == "missing_relation":
        target["observation"]["checks"] = []
    elif defect == "explicit_pose":
        target["observation"]["checks"].append({**deepcopy(source["observation"]["checks"][0]), "key": "pose", "state": "unclear"})
    elif defect in {"explicit_uncertain", "explicit_negative"}:
        target["state"] = "uncertain" if defect == "explicit_uncertain" else "violated"
    else:
        source["observation"]["protocol"] = "grounded-v1"
    v = next(v for v in parse_output(raw, cs, True) if v.constraint_id == "action")
    assert v.state is not State.SAT and "pose_source" not in v.observation


@pytest.mark.parametrize("check_state,expected", [("supported", State.SAT), ("contradicted", State.VIO), ("unclear", State.UNC)])
def test_missing_state_derived_only_after_validated_checks(check_state, expected):
    c, row = _attribute_without_state()
    row["observation"]["checks"][0]["state"] = check_state
    original = deepcopy(row)
    v = parse_output({"verdicts": [row]}, [c], require_grounding=True)[0]
    assert v.state is expected and v.observation_status == "validated" and not v.issues
    assert v.state_provided is False and row == original
    assert v.score == {State.SAT: 1.0, State.VIO: 0.0, State.UNC: .5}[expected]
    assert v.corrections == [{"reason": "missing_state_from_validated_checks", "before": None, "after": expected.value}]
    assert Verdict.from_dict(v.to_dict()).to_dict() == v.to_dict()


@pytest.mark.parametrize("state", ["uncertain", "violated"])
def test_explicit_nonpositive_state_is_not_treated_as_missing(state):
    c, row = _attribute_without_state()
    row.update(state=state, state_provided=False)  # Model cannot spoof provenance.
    v = parse_output({"verdicts": [row]}, [c], require_grounding=True)[0]
    assert v.state is State.UNC and v.state_provided is True
    assert "state_observation_conflict" in v.issues and not v.corrections


@pytest.mark.parametrize("defect", ["null_state", "unknown_state", "empty_state", "invalid_score", "missing_check", "bad_anchor", "wrong_entity", "invalid_reference"])
def test_missing_or_invalid_summary_never_bypasses_observation_failures(defect):
    c, row = _attribute_without_state()
    obs = row["observation"]
    if defect == "null_state":
        row["state"] = None
    elif defect == "unknown_state":
        row["state"] = "looks_good"
    elif defect == "empty_state":
        row["state"] = ""
    elif defect == "invalid_score":
        row["score"] = float("nan")
    elif defect == "missing_check":
        obs["checks"] = []
    elif defect == "bad_anchor":
        obs["participants"]["subject"]["bbox"] = []
    elif defect == "wrong_entity":
        obs["participants"]["subject"]["entity"] = "e2"
    else:
        obs["participants"]["subject"].update(count_source="unknown", instance_ids=["i1"])
    v = parse_output({"verdicts": [row]}, [c], require_grounding=True)[0]
    assert v.state is State.UNC and v.issues and v.observation_status == "invalid"
    if defect.endswith("state"):
        assert "invalid_state" in v.issues and v.state_provided


def test_missing_state_does_not_upgrade_legacy_ungrounded_observation():
    c, row = _attribute_without_state()
    row["observation"].pop("protocol")
    v = parse_output({"verdicts": [row]}, [c])[0]
    assert v.state is State.UNC and "state_observation_conflict" in v.issues


@pytest.mark.parametrize("key", ["pose", "property"])
@pytest.mark.parametrize("state,expected", [("supported", State.SAT), ("contradicted", State.VIO), ("unclear", State.UNC)])
def test_pose_attribute_checks_preserve_reported_judgment(key, state, expected):
    c, row = _attribute_without_state()
    c = Constraint(c.id, Type.ATTRIBUTE, "jumping pose", c.subject, {"attr": "pose", "value": "jumping"}, c.subject_id)
    check = row["observation"]["checks"][0]
    check.update(key=key, state=state, basis=["visible_pose"], evidence="Reported body posture")
    original = deepcopy(row)
    v = parse_output({"verdicts": [row]}, [c], require_grounding=True)[0]
    assert v.state is expected and v.observation_status == "validated" and not v.issues
    assert row == original
    assert v.observation["checks"][0]["key"] == "property"
    assert v.observation["checks"][0]["basis"] == ["visible_pose"]
    aliases = [x for x in v.corrections if x.get("reason") == "pose_attribute_check_alias"]
    assert len(aliases) == (key == "pose")


@pytest.mark.parametrize("defect", ["wrong_entity", "bad_box", "missing_evidence", "bad_basis", "bad_anchor", "duplicate_pose", "conflicting_property", "explicit_uncertain", "legacy"])
def test_pose_alias_does_not_bypass_invalid_or_conflicting_evidence(defect):
    c, row = _attribute_without_state()
    c = Constraint(c.id, Type.ATTRIBUTE, "pose", c.subject, {"attr": "pose", "value": "sitting"}, c.subject_id)
    obs = row["observation"]
    check = obs["checks"][0]
    check.update(key="pose", basis=["visible_pose"])
    if defect == "wrong_entity":
        obs["participants"]["subject"]["entity"] = "other"
    elif defect == "bad_box":
        obs["participants"]["subject"]["bbox"] = []
    elif defect == "missing_evidence":
        check["evidence"] = ""
    elif defect == "bad_basis":
        check["basis"] = ["relative_layout"]
    elif defect == "bad_anchor":
        check["anchors"] = ["unknown"]
    elif defect == "duplicate_pose":
        obs["checks"].append(deepcopy(check))
    elif defect == "conflicting_property":
        obs["checks"].append({**check, "key": "property", "state": "contradicted"})
    elif defect == "explicit_uncertain":
        row["state"] = "uncertain"
    else:
        obs["protocol"] = "grounded-v1"
    v = parse_output({"verdicts": [row]}, [c], require_grounding=True)[0]
    assert v.state is State.UNC and v.observation_status == "invalid" and v.issues
    if defect == "conflicting_property":
        assert "ambiguous_pose_property_checks" in v.issues


@pytest.mark.parametrize("attr", ["color", "material", "pattern"])
@pytest.mark.parametrize("key", ["pose", "property"])
def test_pose_evidence_cannot_establish_unrelated_attribute(attr, key):
    c, row = _attribute_without_state()
    c = Constraint(c.id, Type.ATTRIBUTE, "property", c.subject, {"attr": attr, "value": "target"}, c.subject_id)
    row["observation"]["checks"][0].update(key=key, basis=["visible_pose"])
    v = parse_output({"verdicts": [row]}, [c], require_grounding=True)[0]
    assert v.state is State.UNC and v.observation_status == "invalid" and v.issues
    assert not any(x.get("reason") == "pose_attribute_check_alias" for x in v.corrections)


def test_count_observation_mode_derives_total_and_judgment_without_showing_target():
    import json
    c = Constraint("count", Type.COUNT, "exactly 37 objects", "object", {"mode": "exact", "n": 37}, "e1")
    prompt = build_prompt([c])
    requests = json.loads(prompt.split("检查清单（数量目标留在程序内，只枚举实际可辨主体）：\n")[1])
    assert "37" not in json.dumps(requests) and "params" not in requests[0]
    assert c.target_n == 37 and requests[0]["decision_mode"] == "observe"
    obs = grounded_count_observation(c, 3)
    obs.update(decision_mode="observe")
    obs.pop("observed_count")
    raw = {"verdicts": [{"constraint_id": c.id, "observation": obs}]}
    original = deepcopy(raw)
    v = parse_output(raw, [c], require_grounding=True)[0]
    assert v.state is State.VIO and v.observation["observed_count"] == 3 and not v.issues
    assert any(row.get("field") == "observed_count" for row in v.corrections)
    assert raw == original


def test_count_observation_mode_does_not_repair_inconsistent_explicit_total():
    c = count_constraint()
    obs = grounded_count_observation(c, 2)
    obs.update(decision_mode="observe", observed_count=3)
    v = parse_output({"verdicts": [{"constraint_id": c.id, "observation": obs}]}, [c])[0]
    assert v.state is State.UNC and v.issues == ["count_instance_mismatch"]


@pytest.mark.parametrize("reverse", [False, True])
def test_member_only_observations_derive_unique_references_and_shared_source(reverse):
    c = Constraint("count", Type.COUNT, "one", "subject", {"mode": "exact", "n": 1})
    a = action_constraint()
    ex = Constraint("exists", Type.COUNT, "exists", "subject", {"mode": "exist", "n": 1})
    obs = grounded_pursuit_observation(a)
    obs.pop("checks")
    obs.pop("facts")
    obs["decision_mode"] = "facts"
    count = grounded_count_observation(c, 1)
    count["decision_mode"] = "observe"
    rows = [{"constraint_id": c.id, "observation": count}, {"constraint_id": a.id, "observation": obs},
            {"constraint_id": ex.id, "observation": {"scope": "shared", "decision_mode": "observe"}}]
    raw = {"verdicts": list(reversed(rows)) if reverse else rows}
    original = deepcopy(raw)
    vs = parse_output(raw, [c, a, ex], require_grounding=True)
    assert all(v.state is State.SAT and not v.issues for v in vs)
    participant = vs[1].observation["participants"]["subject"]
    assert participant["count_source"] == "count" and participant["instance_ids"] == ["instance_0"]
    assert vs[1].observation["facts"]["subject_direction"] == "left"
    assert vs[2].observation["shared_from"] == "count" and raw == original
    assert any(row.get("reason") == "unique_entity_inventory" for row in vs[1].corrections)


@pytest.mark.parametrize("defect", ["ambiguous", "invalid_source", "wrong_explicit", "missing_member"])
def test_reference_inference_never_guesses_ambiguous_or_damaged_sources(defect):
    c = Constraint("count", Type.COUNT, "one", "subject", {"mode": "exact", "n": 1})
    a = action_constraint()
    obs = grounded_pursuit_observation(a)
    obs.pop("checks")
    obs.pop("facts")
    obs["decision_mode"] = "facts"
    count = grounded_count_observation(c, 2 if defect == "missing_member" else 1)
    rows = [raw_verdict(c, count), {"constraint_id": a.id, "observation": obs}]
    cs = [c, a]
    if defect == "ambiguous":
        other = Constraint("other", Type.COUNT, "one", "subject", {"mode": "at_least", "n": 1})
        cs.append(other)
        rows.append(raw_verdict(other, deepcopy(count)))
    elif defect == "invalid_source":
        count["structure"]["state"] = "ambiguous"
    elif defect == "wrong_explicit":
        obs["participants"]["subject"]["count_source"] = "unknown"
    v = next(v for v in parse_output({"verdicts": rows}, cs, require_grounding=True) if v.constraint_id == a.id)
    assert v.state is State.UNC and v.issues
    assert "instance_ids" not in v.observation["participants"]["subject"]


@pytest.mark.parametrize("defect", ["wrong_identity", "bad_box", "explicit_negative", "no_relation"])
def test_derived_binding_check_requires_valid_roles_and_preserves_explicit_claims(defect):
    from tests.support import grounded_anchor
    c = Constraint("spatial", Type.SPATIAL, "left", "object", {"relation": "left_of", "reference": "target"}, "e1", "e2")
    obs = {"protocol": "grounded-v2", "participants": {
        "subject": grounded_anchor("e1", [.1, .2, .3, .6]), "reference": grounded_anchor("e2", [.6, .2, .8, .6])},
        "checks": [{"key": "relation", "state": "supported", "evidence": "left", "basis": ["relative_layout"], "anchors": ["subject", "reference"]}]}
    if defect == "wrong_identity":
        obs["participants"]["subject"]["entity"] = "e2"
    elif defect == "bad_box":
        obs["participants"]["subject"]["bbox"] = []
    elif defect == "explicit_negative":
        obs["checks"].append({"key": "roles", "state": "contradicted", "evidence": "wrong visual identity",
                              "basis": ["identity"], "anchors": ["subject", "reference"]})
    else:
        obs["checks"] = []
    v = parse_output({"verdicts": [raw_verdict(c, obs)]}, [c], require_grounding=True)[0]
    assert v.state is not State.SAT
    if defect == "explicit_negative":
        assert v.state is State.VIO
        assert next(row for row in v.observation["checks"] if row["key"] == "roles")["state"] == "contradicted"


def test_member_only_mixed_direction_stays_uncertain_without_summary_filling():
    c = action_constraint()
    obs = grounded_pursuit_observation(c)
    obs.pop("checks")
    obs.pop("facts")
    obs["decision_mode"] = "facts"
    first = obs["participants"]["subject"]["members"][0]
    obs["participants"]["subject"]["members"].append({**first, "instance_id": "instance_1", "direction": "right"})
    v = parse_output({"verdicts": [{"constraint_id": c.id, "observation": obs}]}, [c])[0]
    assert v.state is State.UNC and not v.issues and v.observation["facts"]["subject_direction"] == "mixed"


def test_corrected_count_is_reusable_for_shared_participants_progress_and_regions():
    from src.verifier.evidence import usable_observation
    from src.verifier.grounding import repair_focus
    from src.verifier.observation import target_change
    from tests.support import grounded_anchor
    c = Constraint("count", Type.COUNT, "four objects", "object", {"mode": "exact", "n": 4}, "e1")
    ex = Constraint("exists", Type.COUNT, "exists", "object", {"mode": "exist", "n": 1}, "e1")
    attr = Constraint("attr", Type.ATTRIBUTE, "red", "object", {"attr": "color", "value": "red"}, "e1")
    participant = grounded_anchor("e1", [.1, .1, .9, .9])
    participant.update(count_source="count", instance_ids=[f"instance_{i}" for i in range(3)])
    obs = {"protocol": "grounded-v2", "participants": {"subject": participant}, "checks": [
        {"key": "property", "state": "supported", "evidence": "red surfaces", "basis": ["visible_property"], "anchors": ["subject"]}]}
    out = parse_output({"verdicts": [raw_verdict(c, grounded_count_observation(c, 3)),
        raw_verdict(ex, {"scope": "shared", "source_constraint_id": "count"}), raw_verdict(attr, obs)]},
        [c, ex, attr], require_grounding=True)
    assert [v.state for v in out] == [State.VIO, State.SAT, State.SAT]
    assert all(usable_observation(v) for v in out) and not any(v.issues for v in out)
    before = out[0].to_dict()
    assert before["corrections"] == [{"reason": "state_observation_conflict", "before": "satisfied", "after": "violated"}]
    assert Verdict.from_dict(before).to_dict() == before
    assert repair_focus(before, c)
    after = parse_output({"verdicts": [raw_verdict(c, grounded_count_observation(c, 4))]}, [c])[0].to_dict()
    assert target_change(before, after)["improved"] and target_change(before, after)["distance_delta"] == 1
    legacy = deepcopy(before)
    legacy["issues"], legacy["corrections"] = ["state_observation_conflict"], []
    assert usable_observation(legacy)
    legacy["issues"].append("unknown_problem")
    assert not usable_observation(legacy) and repair_focus(legacy, c) is None


@pytest.mark.parametrize("reverse", [False, True])
def test_conflicting_source_invalidates_shared_and_participant_independent_of_order(reverse):
    from tests.support import grounded_anchor
    c = Constraint("count", Type.COUNT, "count", "object", {"mode": "exact", "n": 4}, "e1")
    c2 = Constraint("other_count", Type.COUNT, "count", "object", {"mode": "at_least", "n": 1}, "e1")
    ex = Constraint("exists", Type.COUNT, "exists", "object", {"mode": "exist", "n": 1}, "e1")
    attr = Constraint("attr", Type.ATTRIBUTE, "red", "object", {"attr": "color", "value": "red"}, "e1")
    anchor = grounded_anchor("e1", [.1, .1, .9, .9])
    anchor.update(count_source="count", instance_ids=["instance_0"])
    observation = {"protocol": "grounded-v2", "participants": {"subject": anchor}, "checks": [
        {"key": "property", "state": "supported", "evidence": "red", "basis": ["visible_property"], "anchors": ["subject"]}]}
    rows = [raw_verdict(c, grounded_count_observation(c, 3)), raw_verdict(c2, grounded_count_observation(c2, 4)),
            raw_verdict(ex, {"scope": "shared", "source_constraint_id": "count"}), raw_verdict(attr, observation)]
    out = parse_output({"verdicts": list(reversed(rows)) if reverse else rows}, [c, c2, ex, attr], require_grounding=True)
    assert all(v.state is State.UNC for v in out)
    assert "invalid_shared_observation" in out[2].issues
    assert "invalid_participant_count_reference" in out[3].issues


@pytest.mark.parametrize("structure", ["ambiguous", "incoherent", "missing", "malformed"])
def test_structure_report_cannot_be_accepted_as_complete_count(structure):
    from src.verifier.observation import target_evidence, issue_category
    c = count_constraint()
    obs = grounded_count_observation(c, 2)
    if structure == "missing":
        obs.pop("structure")
    elif structure == "malformed":
        obs["structure"] = {"state": [], "evidence": "unknown"}
    else:
        obs["structure"] = {"state": structure, "evidence": "parts cannot be assigned to separate subjects"}
    v = parse_output({"verdicts": [raw_verdict(c, obs)]}, [c], require_grounding=True)[0]
    assert v.state is State.UNC and target_evidence(v.to_dict()) is None
    assert issue_category(v) == ("report_error" if structure in {"missing", "malformed"} else "visual_uncertainty")


@pytest.mark.parametrize("difference", ["direction", "pose", "unknown"])
def test_member_differences_are_not_hidden_by_a_group_summary(difference):
    c = action_constraint()
    obs = grounded_pursuit_observation(c)
    obs.pop("checks")
    obs["decision_mode"] = "facts"
    members = obs["participants"]["subject"]["members"]
    members.append({**members[0], "instance_id": "instance_1"})
    if difference == "pose":
        members[1]["pose"] = "static"
        key, aggregate = "subject_pose", "mixed"
    else:
        members[1]["direction"] = "unclear" if difference == "unknown" else "right"
        key, aggregate = "subject_direction", "unclear" if difference == "unknown" else "mixed"
    v = parse_output({"verdicts": [{"constraint_id": c.id, "observation": obs}]}, [c])[0]
    assert v.state is State.UNC and "group_member_fact_conflict" in v.issues
    obs["facts"][key] = aggregate
    v = parse_output({"verdicts": [{"constraint_id": c.id, "observation": obs}]}, [c])[0]
    assert v.state is State.UNC and v.observation_status == "validated" and not v.issues


@pytest.mark.parametrize("missing", ["reference", "coverage"])
def test_group_action_cannot_omit_inventory_members(missing):
    c = Constraint("count", Type.COUNT, "two", "subject", {"mode": "exact", "n": 2})
    a = action_constraint()
    obs = grounded_pursuit_observation(a)
    if missing == "coverage":
        obs["participants"]["subject"].update(count_source="count", instance_ids=["instance_0"])
    out = parse_output({"verdicts": [raw_verdict(c, grounded_count_observation(c, 2)), raw_verdict(a, obs)]}, [c, a])[1]
    assert out.state is State.UNC and out.issues
    assert out.issues == ["missing_participant_count_reference" if missing == "reference" else "incomplete_member_coverage"]


def test_old_protocol_can_be_replayed_but_not_used_as_new_online_evidence():
    c = count_constraint()
    obs = grounded_count_observation(c, 2)
    obs["protocol"] = "grounded-v1"
    obs.pop("structure")
    payload = {"verdicts": [raw_verdict(c, obs)]}
    assert parse_output(payload, [c])[0].state is State.SAT
    assert parse_output(payload, [c], require_grounding=True)[0].state is State.UNC


def test_judge_trace_redaction_preserves_semantic_check_keys_but_not_secrets():
    from src.verifier.judge import redact_response
    payload = {"key": "private", "verdicts": [{"observation": {"checks": [
        {"key": "property", "api_key": "private", "evidence": "red"},
        {"key": "secret_other_name"}]}}]}
    sanitized = redact_response(payload)
    assert sanitized["key"] == "[REDACTED]"
    checks = sanitized["verdicts"][0]["observation"]["checks"]
    assert checks[0]["key"] == "property" and checks[0]["api_key"] == "[REDACTED]"
    assert checks[1]["key"] == "[REDACTED]" and payload["key"] == "private"


@pytest.mark.parametrize("case,expected", [("valid", State.SAT), ("unknown", State.UNC),
                                           ("opposite", State.VIO), ("geometry", State.UNC)])
def test_explicit_facts_mode_derives_only_consistent_reported_facts(case, expected):
    from src.verifier.judge import parse_output
    c = action_constraint()
    obs = grounded_pursuit_observation(c)
    obs.pop("checks")
    obs["decision_mode"] = "facts"
    if case == "unknown":
        obs["facts"]["subject_direction"] = "unclear"
        obs["participants"]["subject"]["members"][0]["direction"] = "unclear"
    elif case == "opposite":
        obs["facts"]["object_direction"] = "right"
        obs["participants"]["object"]["members"][0]["direction"] = "right"
    elif case == "geometry":
        obs["facts"].update(subject_direction="right", object_direction="right")
        for participant in obs["participants"].values():
            participant["members"][0]["direction"] = "right"
    raw = {"verdicts": [{"constraint_id": c.id, "observation": obs}]}
    original = deepcopy(raw)
    v = parse_output(raw, [c], require_grounding=True)[0]
    assert v.state is expected and raw == original
    if case == "geometry":
        assert v.issues == ["pursuit_geometry_fact_conflict"]
    else:
        assert v.observation_status == "validated" and not v.issues
        assert v.observation["decision_source"] == "program_from_reported_facts"


def test_legacy_multiple_conflicts_are_preserved_and_not_fixed():
    from src.verifier.observation import issue_category, protocol_blocked
    c = action_constraint()
    obs = grounded_pursuit_observation(c)
    obs["protocol"] = "grounded-v1"
    obs["facts"].update(subject_direction="right", object_direction="right")
    obs["checks"][-1]["state"] = "contradicted"
    v = parsed_verdict(c, obs)
    assert set(v.issues) == {"pursuit_fact_check_conflict", "pursuit_geometry_fact_conflict"}
    assert issue_category(v) == "evidence_conflict" and protocol_blocked([v])
    obs["decision_mode"] = "facts"
    assert "invalid_fact_decision_mode" in parsed_verdict(c, obs).issues


@pytest.mark.parametrize("bad_reference", [False, True])
def test_participants_link_to_same_entity_inventory(bad_reference):
    c, a = count_constraint(n=1), action_constraint()
    # Both helper constraints use c1; assign the action a separate ID.
    a = Constraint("c2", a.type, a.text, c.subject, {"action": "chase", "object": a.action_object})
    obs = grounded_pursuit_observation(a)
    obs["participants"]["subject"].update(count_source="c1", instance_ids=["missing" if bad_reference else "instance_0"])
    out = parse_output({"verdicts": [raw_verdict(c, grounded_count_observation(c, 1)),
                                     raw_verdict(a, obs)]}, [c, a], require_grounding=True)
    assert bool(out[1].issues) == bad_reference


def test_judge_keeps_raw_response_separate_from_normalized_and_redacts():
    from src.verifier.judge import VLMJudge
    c = count_constraint(n=2)
    raw = {"api_key": "private", "verdicts": [raw_verdict(c, grounded_count_observation(c, 3))]}
    class Chat:
        def vision_json(self, text, image):
            return raw
    judge = VLMJudge(Chat())
    verdict = judge.verify("https://example.com/image?signature=private", [c])[0]
    trace = judge.traces[0]
    assert trace["image"] == "https://example.com/image"
    assert trace["attempts"][0]["response"]["api_key"] == "[REDACTED]"
    assert trace["attempts"][0]["response"]["verdicts"][0]["state"] == "satisfied"
    assert trace["verdicts"][0]["state"] == verdict.state.value == "violated"
    assert "expected_count" not in raw["verdicts"][0]["observation"]


def test_judge_failure_keeps_failed_attempt_without_stale_response():
    from src.verifier.judge import VLMJudge
    class Chat:
        def vision_json(self, text, image):
            raise RuntimeError("terminal")
    judge = VLMJudge(Chat())
    with pytest.raises(RuntimeError):
        judge.verify("fake://image", [count_constraint()])
    trace = judge.traces[0]
    assert trace["status"] == "failed" and len(trace["attempts"]) == 1
    assert "response" not in trace["attempts"][0]


@pytest.mark.parametrize("label", ["person", "animal", "container", "geometric shape"])
def test_count_does_not_copy_target(label):
    v = parsed_verdict(count_constraint(label, 2), count_observation(3))
    assert v.state is State.VIO and v.score == 0
    assert not v.issues and v.corrections[0]["reason"] == "state_observation_conflict"


@pytest.mark.parametrize("defect", ["length", "duplicate_id", "duplicate_location", "unidentifiable", "ambiguous"])
def test_contradictory_or_ambiguous_instances_cannot_pass(defect):
    obs = count_observation(2)
    if defect == "length":
        obs["observed_count"] = 4
    elif defect == "duplicate_id":
        obs["instances"][1]["id"] = obs["instances"][0]["id"]
    elif defect == "duplicate_location":
        obs["instances"][1]["location"] = obs["instances"][0]["location"]
    elif defect == "unidentifiable":
        obs["instances"][1]["identifiable"] = False
    else:
        obs["ambiguous"] = True
    v = parsed_verdict(count_constraint(), obs)
    assert v.state is State.UNC and v.observation_status == "invalid"


def test_existence_needs_one_clear_instance_not_exact_total():
    c = Constraint("c1", Type.COUNT, "exists", "object", {"mode": "exist", "n": 1})
    assert parsed_verdict(c, count_observation(1, ambiguous=True)).state is State.SAT
    assert parsed_verdict(c, count_observation(0)).state is State.VIO


@pytest.mark.parametrize("label", ["person", "animal", "vehicle", "abstract agent"])
def test_optional_temporal_cue_is_not_required(label):
    obs = check_observation(("supported",) * 3)
    obs["checks"].append({"key": "distance_shrinking", "required": True,
                          "state": "unclear", "evidence": "not visible in a still image"})
    v = parsed_verdict(action_constraint(label), obs)
    assert v.state is State.SAT and v.observation_status == "validated"
    assert len(v.observation["checks"]) == 3


@pytest.mark.parametrize("bad_key", ["roles", "pose", "relation"])
def test_required_contradiction_is_not_hidden_as_optional(bad_key):
    obs = check_observation(("supported",) * 3)
    for check in obs["checks"]:
        if check["key"] == bad_key:
            check.update(state="contradicted", required=False)
    assert parsed_verdict(action_constraint(), obs).state is State.VIO


def test_required_unclear_and_missing_checks_are_uncertain():
    assert parsed_verdict(action_constraint(), check_observation()).state is State.UNC
    assert parsed_verdict(action_constraint(), {"checks": []}).state is State.UNC


def test_spatial_and_attribute_evidence_protocol():
    spatial = Constraint("c1", Type.SPATIAL, "left", "A", {"relation": "left_of", "reference": "B"})
    obs = check_observation(("supported", "supported", "supported"))
    obs["checks"] = [x for x in obs["checks"] if x["key"] != "pose"]
    assert parsed_verdict(spatial, obs).state is State.SAT
    attribute = Constraint("c1", Type.ATTRIBUTE, "color", "object", {"attr": "color", "value": "red"})
    assert parsed_verdict(attribute, {"checks": [{"key": "property", "state": "supported",
                                         "evidence": "surface is red"}]}).state is State.SAT


@pytest.mark.parametrize("score", [-1, 4, float("nan"), float("inf"), "bad", True])
def test_invalid_score_cannot_pass(score):
    v = parsed_verdict(count_constraint(), count_observation(2), score=score)
    assert v.state is State.UNC and "invalid_score" in v.issues


def test_new_missing_observation_is_uncertain_legacy_loading_is_preserved():
    raw = {"constraint_id": "c1", "state": "satisfied", "score": 1}
    assert Verdict.from_dict(raw).state is State.SAT
    assert parse_output({"verdicts": [raw]}, [count_constraint()])[0].state is State.UNC


@pytest.mark.parametrize("out", [None, [], "invalid", {"verdicts": 4}, {"verdicts": []}])
def test_malformed_output_is_not_accepted(out):
    assert parse_output(out, [count_constraint()])[0].state is State.UNC


def test_duplicate_verdict_cannot_bypass_invalid_observation():
    v = parsed_verdict(count_constraint(), count_observation(2))
    raw = v.to_dict()
    duplicate = parse_output({"verdicts": [raw, raw]}, [count_constraint()])[0]
    assert duplicate.state is State.UNC and "duplicate_verdict" in duplicate.issues
    vector = SatisfactionVector([duplicate])
    assert not vector.full()


def test_observation_prompt_does_not_add_calls_or_sample_specific_rules():
    prompt = build_prompt([action_constraint("abstract agent")])
    assert "observation" in prompt and "observed_count" in prompt
    assert "ge2_0616" not in prompt and "flamingo" not in prompt.lower()


@pytest.mark.parametrize("label", ["person", "bird", "box", "abstract shape"])
def test_single_witness_proves_existence_without_claiming_total(label):
    c = existence_constraint(label=label)
    v = parse_output({"verdicts": [raw_verdict(c, witness_observation())]}, [c])[0]
    assert v.state is State.SAT and v.observation_status == "validated"
    assert "observed_count" not in v.observation and "instances" not in v.observation


def test_ambiguity_elsewhere_does_not_cancel_clear_existence_witness():
    c = existence_constraint()
    assert parse_output({"verdicts": [raw_verdict(c, witness_observation(ambiguous=True))]}, [c])[0].state is State.SAT


@pytest.mark.parametrize("state", ["satisfied", "violated", "uncertain"])
def test_empty_witness_cannot_prove_absence_or_presence(state):
    c = existence_constraint()
    v = parse_output({"verdicts": [raw_verdict(c, witness_observation(0), state)]}, [c])[0]
    assert v.state is State.UNC and "empty_existence_witness" in v.issues


@pytest.mark.parametrize("defect", ["observed_count", "instances", "unidentifiable", "duplicate", "no_location"])
def test_bad_witness_is_not_accepted(defect):
    c, obs = existence_constraint(), witness_observation()
    if defect in ("observed_count", "instances"):
        obs[defect] = 4 if defect == "observed_count" else []
    elif defect == "unidentifiable":
        obs["witnesses"][0]["identifiable"] = False
    elif defect == "duplicate":
        obs["witnesses"] *= 2
    else:
        obs["witnesses"][0].pop("location")
    assert parse_output({"verdicts": [raw_verdict(c, obs)]}, [c])[0].state is State.UNC


def test_witness_cannot_satisfy_exact_count():
    assert parsed_verdict(count_constraint(), witness_observation()).state is State.UNC


def test_complete_zero_can_establish_absence():
    c = existence_constraint()
    assert parsed_verdict(c, {**count_observation(0), "scope": "complete"}, "violated").state is State.VIO


def test_legacy_partial_list_is_not_silently_reinterpreted():
    c = existence_constraint()
    legacy = {**count_observation(1), "observed_count": 4}
    old = deepcopy(legacy)
    v = parsed_verdict(c, legacy)
    assert v.state is State.UNC and "count_instance_mismatch" in v.issues
    assert legacy == old


def test_shared_complete_observation_reused_with_no_extra_response():
    exact = Constraint("exact", Type.COUNT, "count", "box", {"mode": "exact", "n": 2}, "e1")
    exists = existence_constraint(label="box")
    response = {"verdicts": [raw_verdict(exists, {"scope": "shared", "source_constraint_id": "exact"}),
                             raw_verdict(exact, {**count_observation(2), "scope": "complete"})]}
    old = deepcopy(response)
    out = parse_output(response, [exists, exact])
    assert all(v.state is State.SAT for v in out)
    assert out[0].observation["shared_from"] == "exact" and out[0].observation["mode"] == "exist"
    assert out[1].observation["mode"] == "exact" and response == old


@pytest.mark.parametrize("defect", ["different_entity", "unknown", "cycle", "invalid_source", "duplicate_source"])
def test_shared_invalid_references_never_promote(defect):
    exact = Constraint("exact", Type.COUNT, "count", "object", {"mode": "exact", "n": 2}, "e1")
    exists = existence_constraint(eid="e2" if defect == "different_entity" else "e1")
    source = raw_verdict(exact, count_observation(2))
    dest = raw_verdict(exists, {"scope": "shared", "source_constraint_id": "unknown" if defect == "unknown" else "exact"})
    if defect == "cycle":
        source["observation"] = {"scope": "shared", "source_constraint_id": "exists"}
    elif defect == "invalid_source":
        source["observation"]["observed_count"] = 3
    rows = [source, dest] + ([deepcopy(source)] if defect == "duplicate_source" else [])
    out = parse_output({"verdicts": rows}, [exact, exists])
    assert out[1].state is State.UNC


@pytest.mark.parametrize("second", ["complete", "witness"])
def test_same_entity_conflicting_observations_are_downgraded(second):
    a = Constraint("exact", Type.COUNT, "count", "object", {"mode": "exact", "n": 0}, "e1")
    b = existence_constraint()
    obs = witness_observation() if second == "witness" else count_observation(2)
    out = parse_output({"verdicts": [raw_verdict(a, count_observation(0)), raw_verdict(b, obs)]}, [a, b])
    assert all(v.state is State.UNC and "conflicting_entity_counts" in v.issues for v in out)


def test_shared_wrong_exact_total_does_not_prevent_positive_existence():
    c = Constraint("exact", Type.COUNT, "exact", "object", {"mode": "exact", "n": 4}, "e1")
    ex = existence_constraint()
    out = parse_output({"verdicts": [raw_verdict(c, count_observation(3), "violated"),
                                     raw_verdict(ex, {"scope": "shared", "source_constraint_id": "exact"})]}, [c, ex])
    assert out[0].state is State.VIO and out[1].state is State.SAT


@pytest.mark.parametrize("defect", ["duplicate_box", "unknown_box", "nonfinite_box", "fused", "no_identity_evidence"])
def test_grounded_count_requires_separable_visible_regions(defect):
    c = count_constraint()
    obs = grounded_count_observation(c, 2)
    if defect == "duplicate_box":
        obs["instances"][1]["bbox"] = obs["instances"][0]["bbox"]
    elif defect == "unknown_box":
        obs["instances"][0]["bbox"] = None
    elif defect == "nonfinite_box":
        obs["instances"][0]["bbox"][0] = float("nan")
    elif defect == "fused":
        obs["instances"][0]["integrity"] = "fused"
    else:
        obs["instances"][0]["visual_evidence"] = ""
    assert parsed_verdict(c, obs).state is State.UNC


def test_grounded_count_accepts_separate_similar_instances():
    c = count_constraint()
    obs = grounded_count_observation(c, 2)
    out = parsed_verdict(c, obs)
    assert out.state is State.SAT and out.observation["grounding_status"] == "validated"


def test_grounded_zero_count_needs_scene_evidence_not_invented_boxes():
    c = count_constraint()
    obs = grounded_count_observation(c, 0)
    assert parsed_verdict(c, obs, "violated").observation_status == "validated"
    obs.pop("scene_evidence")
    assert parsed_verdict(c, obs, "violated").state is State.UNC


def test_grounded_shared_existence_preserves_entity_and_locations():
    c = Constraint("exact", Type.COUNT, "count", "box", {"mode": "exact", "n": 2}, "e1")
    ex = existence_constraint(label="box")
    out = parse_output({"verdicts": [raw_verdict(c, grounded_count_observation(c, 2)),
                                     raw_verdict(ex, {"scope": "shared", "source_constraint_id": "exact"})]}, [c, ex], require_grounding=True)
    assert all(v.state is State.SAT for v in out)
    assert out[1].observation["instances"] == out[0].observation["instances"]


def test_live_judge_requires_grounding_without_extra_request():
    from src.verifier.judge import VLMJudge
    c = count_constraint()
    class Chat:
        calls = 0
        def vision_json(self, text, image):
            self.calls += 1
            assert "grounded-v2" in text
            return {"verdicts": [raw_verdict(c, count_observation(2))]}
    chat = Chat()
    out = VLMJudge(chat).verify("fake://image", [c])
    assert out[0].state is State.UNC and "missing_or_unknown_grounding_protocol" in out[0].issues
    assert chat.calls == 1


@pytest.mark.parametrize("direction", ["left", "right", "up", "down"])
def test_pursuit_direction_uses_travel_order_not_fixed_screen_side(direction):
    c = action_constraint()
    obs = grounded_pursuit_observation(c, direction)
    # No dust, speed difference, look-back or temporal change is required.
    assert parsed_verdict(c, obs).state is State.SAT


@pytest.mark.parametrize("defect", ["role_swap", "temporal_basis", "background_basis", "reversed_geometry", "fact_check_conflict", "malformed_direction"])
def test_pursuit_fact_and_basis_conflicts_cannot_be_accepted(defect):
    c = action_constraint()
    obs = grounded_pursuit_observation(c)
    if defect == "role_swap":
        obs["participants"]["subject"]["entity"] = c.action_object
    elif defect.endswith("basis"):
        obs["checks"][-1]["basis"] = ["temporal_change" if defect == "temporal_basis" else "background"]
    elif defect == "reversed_geometry":
        p = obs["participants"]
        p["subject"]["bbox"], p["object"]["bbox"] = p["object"]["bbox"], p["subject"]["bbox"]
    elif defect == "fact_check_conflict":
        obs["checks"][-1]["state"] = "contradicted"
        obs["checks"][-1]["evidence"] = "no speed difference and no look-back"
    else:
        obs["facts"]["subject_direction"] = []
    assert parsed_verdict(c, obs).state is State.UNC


def test_observed_opposite_direction_can_be_a_valid_violation():
    c = action_constraint()
    obs = grounded_pursuit_observation(c)
    obs["facts"]["object_direction"] = "right"
    obs["participants"]["object"]["members"][0]["direction"] = "right"
    obs["checks"][-1]["state"] = "contradicted"
    assert parsed_verdict(c, obs, "violated").state is State.VIO


def test_unknown_direction_does_not_become_definite_failure():
    c = action_constraint()
    obs = grounded_pursuit_observation(c)
    obs["facts"]["subject_direction"] = "unclear"
    obs["participants"]["subject"]["members"][0]["direction"] = "unclear"
    obs["checks"][-1]["state"] = "unclear"
    assert parsed_verdict(c, obs, "uncertain").observation_status == "validated"


@pytest.mark.parametrize("kind", [Type.ATTRIBUTE, Type.SPATIAL])
def test_grounded_attribute_and_spatial_observations_bind_current_roles(kind):
    from tests.support import grounded_anchor
    from src.verifier.grounding import PROTOCOL
    c = Constraint("c1", kind, "visible", "object", {"relation": "left_of", "reference": "target"})
    roles = {"subject": grounded_anchor("object", [.1, .2, .3, .6])}
    checks = [{"key": "property", "state": "supported", "evidence": "visible property", "basis": ["visible_property"], "anchors": ["subject"]}]
    if kind is Type.SPATIAL:
        roles["reference"] = grounded_anchor("target", [.6, .2, .8, .6])
        checks = [{"key": key, "state": "supported", "evidence": "visible roles and layout", "basis": [basis], "anchors": list(roles)}
                  for key, basis in (("roles", "identity"), ("relation", "relative_layout"))]
    assert parsed_verdict(c, {"protocol": PROTOCOL, "participants": roles, "checks": checks}).state is State.SAT
