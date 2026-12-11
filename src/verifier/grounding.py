"""Check reported visual anchors and facts, never infer pixels or add requests."""
import math
from .evidence import usable_observation

PROTOCOL = "grounded-v2"
LEGACY_PROTOCOL = "grounded-v1"
PROTOCOLS = {PROTOCOL, LEGACY_PROTOCOL}


def complete_inventory(verdicts, entity):
    """Return the unique usable, complete exact inventory for an entity."""
    rows = [v for v in verdicts if usable_observation(v)
            and v.get("observation", {}).get("entity") == entity
            and v["observation"].get("mode") == "exact"
            and v["observation"].get("scope") == "complete"
            and not v["observation"].get("shared_from")]
    return rows[0] if len(rows) == 1 else None


def box_errors(observation):
    """Locate bad reported coordinates without guessing pixels or denominators."""
    errors = []
    def visit(value, path):
        if isinstance(value, dict):
            for key, child in value.items():
                location = f"{path}.{key}"
                if key == "bbox" and not valid_box(child):
                    errors.append({"path": location, "value": child,
                                   "expected": "finite [x1,y1,x2,y2], 0 <= x1 < x2 <= 1 and 0 <= y1 < y2 <= 1"})
                visit(child, location)
        elif isinstance(value, list):
            for index, child in enumerate(value):
                visit(child, f"{path}[{index}]")
    visit(observation, "observation")
    return errors
PURSUIT = {"chase", "chasing", "follow", "following", "run after", "running after"}
BASIS = {
    "roles": {"identity", "role_assignment"},
    "pose": {"visible_pose", "contact", "support_surface"},
    "relation": {"relative_layout", "orientation", "contact", "support_surface", "attention"},
    "property": {"visible_property"},
}


def action_member_checks(obs, constraint):
    """Aggregate reported member checks; inventory coverage is validated in judge."""
    from .checks import judgment_conflict
    if constraint.type.value != "action" or _norm(constraint.action_verb) in PURSUIT:
        return []
    members = obs.get("participants", {}).get("subject", {}).get("members")
    if members is None:
        return []
    keys = ("pose", "relation") if constraint.action_object else ("pose",)
    if not isinstance(members, list) or not members:
        return ["invalid_action_member_checks"]
    collected, ids = {key: [] for key in keys}, []
    for member in members:
        if not isinstance(member, dict) or not isinstance(member.get("instance_id"), str) or not member["instance_id"].strip():
            return ["invalid_action_member_checks"]
        ids.append(member["instance_id"])
        checks = member.get("checks")
        if not isinstance(checks, list) or not all(isinstance(c, dict) for c in checks):
            return ["invalid_action_member_checks"]
        by_key = {c.get("key"): c for c in checks if isinstance(c.get("key"), str)}
        if len(by_key) != len(checks) or set(by_key) != set(keys):
            return ["invalid_action_member_checks"]
        for key in keys:
            check = by_key[key]
            basis, anchors = check.get("basis"), check.get("anchors")
            if (check.get("state") not in {"supported", "contradicted", "unclear"}
                    or not _norm(check.get("evidence")) or not isinstance(basis, list)
                    or not all(isinstance(b, str) for b in basis) or not set(basis) & BASIS[key]
                    or not isinstance(anchors, list) or not all(isinstance(a, str) for a in anchors)
                    or set(anchors) != ({"subject", "object"} if key == "relation" else {"subject"})):
                return ["invalid_action_member_checks"]
            if judgment_conflict(check):
                return ["check_evidence_conflict"]
            collected[key].append(check)
    if len(set(ids)) != len(ids):
        return ["duplicate_action_member"]
    checks = obs.setdefault("checks", [])
    if not isinstance(checks, list) or not all(isinstance(c, dict) for c in checks):
        return ["invalid_action_member_checks"]
    for key, rows in collected.items():
        states = [c["state"] for c in rows]
        state = "contradicted" if "contradicted" in states else "unclear" if "unclear" in states else "supported"
        explicit = [c for c in checks if c.get("key") == key]
        if explicit:
            if any(c.get("state") != state for c in explicit):
                return ["member_summary_conflict"]
            continue
        checks.append({"key": key, "state": state, "evidence": "Derived from member checks: " + str(dict(zip(ids, states))),
                       "basis": sorted({b for c in rows for b in c["basis"]}),
                       "anchors": ["subject", "object"] if key == "relation" else ["subject"]})
    return []


def _norm(value):
    return " ".join(value.casefold().split()) if isinstance(value, str) else ""


def valid_box(box):
    return (isinstance(box, (list, tuple)) and len(box) == 4
            and all(type(x) in (int, float) and math.isfinite(x) and 0 <= x <= 1 for x in box)
            and box[0] < box[2] and box[1] < box[3])


def _iou(a, b):
    overlap = max(0, min(a[2], b[2]) - max(a[0], b[0])) * max(0, min(a[3], b[3]) - max(a[1], b[1]))
    area = lambda box: (box[2] - box[0]) * (box[3] - box[1])
    return overlap / (area(a) + area(b) - overlap)


def _anchor_issue(anchor):
    if not isinstance(anchor, dict) or not valid_box(anchor.get("bbox")):
        return "invalid_or_unknown_anchor_box"
    if not _norm(anchor.get("visual_evidence")):
        return "missing_anchor_evidence"
    if anchor.get("integrity") != "distinct":
        return "ambiguous_anchor_integrity"
    return ""


def _entity_matches(value, label, eid):
    return isinstance(value, str) and bool(value.strip()) and (value == eid if eid else _norm(value) == _norm(label))


def validate_grounding(obs, constraint, required=False):
    """Return issues. Legacy loading is explicit; live judge requires protocol."""
    if not obs.get("protocol") and not required:
        return []
    if obs.get("protocol") not in PROTOCOLS or (required and obs.get("protocol") != PROTOCOL):
        return ["missing_or_unknown_grounding_protocol"]
    c = constraint
    if c.type.value == "count":
        if obs.get("protocol") == PROTOCOL:
            structure = obs.get("structure")
            if (not isinstance(structure, dict) or not _norm(structure.get("evidence"))
                    or not isinstance(structure.get("state"), str)
                    or structure.get("state") not in {"coherent", "ambiguous", "incoherent"}):
                return ["missing_or_invalid_structure_observation"]
            if structure["state"] != "coherent":
                return ["ambiguous_instance_structure"]
        if not _entity_matches(obs.get("entity"), c.subject, c.subject_id):
            return ["count_entity_mismatch"]
        rows = obs.get("witnesses") if obs.get("scope") == "witness" else obs.get("instances", [])
        if not rows:
            return [] if _norm(obs.get("scene_evidence")) else ["missing_absence_scene_evidence"]
        for row in rows:
            issue = _anchor_issue(row)
            if issue:
                return [issue]
        for i, row in enumerate(rows):
            for other in rows[i + 1:]:
                if _iou(row["bbox"], other["bbox"]) >= .95:
                    return ["indistinguishable_instance_regions"]
        return []

    roles = {"subject": (c.subject, c.subject_id)}
    if c.type.value == "action" and c.action_object:
        roles["object"] = (c.action_object, c.object_id)
    if c.type.value == "spatial":
        roles["reference"] = (c.reference, c.reference_id)
    participants = obs.get("participants")
    if not isinstance(participants, dict) or set(participants) != set(roles):
        return ["missing_or_unknown_participant_roles"]
    for role, (label, eid) in roles.items():
        row = participants[role]
        issue = _anchor_issue(row)
        if issue:
            return [issue]
        if not _entity_matches(row.get("entity"), label, eid):
            return ["participant_role_entity_mismatch"]
    for check in obs.get("checks", []):
        basis, anchors = check.get("basis"), check.get("anchors")
        allowed_basis = BASIS.get(check["key"], set())
        if (obs.get("protocol") == PROTOCOL and c.type.value == "attribute"
                and c.params.get("attr") == "pose" and check["key"] == "property"):
            allowed_basis = allowed_basis | BASIS["pose"]
        if (not isinstance(basis, list) or not basis or not all(isinstance(x, str) for x in basis)
                or not set(basis) & allowed_basis):
            return ["unsupported_check_basis"]
        if (not isinstance(anchors, list) or not anchors or not all(isinstance(x, str) for x in anchors)
                or not set(anchors) <= set(participants) or "subject" not in anchors):
            return ["invalid_check_anchor_reference"]
        if check["key"] in ("roles", "relation") and not set(roles) <= set(anchors):
            return ["incomplete_relation_anchors"]
    if c.type.value == "action" and _norm(c.action_verb) in PURSUIT and c.action_object:
        return _pursuit_issues(obs)
    return []


def pursuit_expectation(obs):
    """Derive layout checks from reported facts, never infer image pixels."""
    facts = obs.get("facts")
    directions = {"left", "right", "up", "down", "unclear", "mixed"}
    if (not isinstance(facts, dict) or not all(isinstance(facts.get(k), str) for k in
            ("subject_direction", "object_direction", "subject_relative_position", "subject_pose"))
            or facts.get("subject_direction") not in directions
            or facts.get("object_direction") not in directions
            or facts.get("subject_relative_position") not in {"behind", "ahead", "side_by_side", "unclear", "mixed"}
            or facts.get("subject_pose") not in {"active", "static", "unclear", "mixed"}):
        return {}, ["missing_or_invalid_pursuit_facts"]
    a, b, pos = facts["subject_direction"], facts["object_direction"], facts["subject_relative_position"]
    opposite = {("left", "right"), ("right", "left"), ("up", "down"), ("down", "up")}
    relation = ("contradicted" if (a, b) in opposite or pos in ("ahead", "side_by_side") else
                "supported" if a == b and a not in {"unclear", "mixed"} and pos == "behind" else "unclear")
    pose = {"active": "supported", "static": "contradicted", "unclear": "unclear", "mixed": "unclear"}[facts["subject_pose"]]
    expected = {"roles": "supported", "pose": pose, "relation": relation}
    issues = []
    if obs.get("protocol") == PROTOCOL:
        issues.extend(_member_issues(obs))
    # 'behind' is travel order in the reported screen direction, not scene depth.
    if a == b and a not in {"unclear", "mixed"} and pos in ("behind", "ahead"):
        s, o = obs["participants"]["subject"]["bbox"], obs["participants"]["object"]["bbox"]
        axis = 0 if a in ("left", "right") else 1
        delta = (s[axis] + s[axis + 2] - o[axis] - o[axis + 2]) / 2
        if abs(delta) > 1e-6:
            behind = delta > 0 if a in ("left", "up") else delta < 0
            if behind != (pos == "behind"):
                issues.append("pursuit_geometry_fact_conflict")
        else:
            issues.append("pursuit_geometry_fact_conflict")
    return expected, issues


def member_summary(participants):
    """Single definition of group summaries; explicit conflicting summaries stay errors."""
    summary = {}
    for role, participant in participants.items():
        members = participant.get("members")
        if not isinstance(members, list) or not members:
            return {}, ["missing_or_invalid_member_observations"]
        keys = {"direction": {"left", "right", "up", "down", "unclear"}}
        if role == "subject":
            keys.update(pose={"active", "static", "unclear"},
                        relative_position={"behind", "ahead", "side_by_side", "unclear"})
        ids = []
        for member in members:
            if (not isinstance(member, dict) or not isinstance(member.get("instance_id"), str)
                    or not member["instance_id"].strip() or not _norm(member.get("evidence"))
                    or any(not isinstance(member.get(k), str) or member[k] not in allowed for k, allowed in keys.items())):
                return {}, ["missing_or_invalid_member_observations"]
            ids.append(member["instance_id"])
        if len(set(ids)) != len(ids):
            return {}, ["duplicate_member_observations"]
        for key in keys:
            values = {row[key] for row in members}
            aggregate = "unclear" if "unclear" in values else next(iter(values)) if len(values) == 1 else "mixed"
            summary[f"{role}_{key}"] = aggregate
        if "instance_ids" in participant:
            expected = participant["instance_ids"]
            if (not isinstance(expected, list) or not all(isinstance(x, str) for x in expected)
                    or len(expected) != len(set(expected)) or set(ids) != set(expected)):
                return {}, ["incomplete_member_coverage"]
    return summary, []


def _member_issues(obs):
    summary, issues = member_summary(obs["participants"])
    if issues:
        return issues
    return ["group_member_fact_conflict"] if any(obs["facts"].get(k) != v for k, v in summary.items()) else []


def _pursuit_issues(obs):
    expected, issues = pursuit_expectation(obs)
    if expected and any(check["state"] != expected[check["key"]] for check in obs["checks"]):
        issues.insert(0, "pursuit_fact_check_conflict")
    return issues


def derive_pursuit_checks(obs, constraint):
    """Explicit facts mode only; contradictory legacy verdicts are never repaired."""
    if (obs.get("protocol") not in PROTOCOLS or constraint.type.value != "action"
            or _norm(constraint.action_verb) not in PURSUIT or not constraint.action_object
            or "checks" in obs):
        return ["invalid_fact_decision_mode"]
    participants = obs.get("participants")
    if not isinstance(participants, dict) or set(participants) != {"subject", "object"}:
        return ["missing_or_unknown_participant_roles"]
    for role, label, eid in (("subject", constraint.subject, constraint.subject_id),
                             ("object", constraint.action_object, constraint.object_id)):
        issue = _anchor_issue(participants[role])
        if issue:
            return [issue]
        if not _entity_matches(participants[role].get("entity"), label, eid):
            return ["participant_role_entity_mismatch"]
    expected, issues = pursuit_expectation(obs)
    if issues:
        return issues
    obs["checks"] = [{"key": key, "state": expected[key],
                      "evidence": "Derived from bound participants and reported facts: " + str(obs["facts"]),
                      "basis": [basis], "anchors": ["subject", "object"]}
                     for key, basis in (("roles", "identity"), ("pose", "visible_pose"),
                                        ("relation", "relative_layout"))]
    obs["decision_source"] = "program_from_reported_facts"
    return []


def count_repair_plan(verdict, constraint):
    """Bounded count route from a checked inventory, never independent detection."""
    if constraint.type.value != "count" or not usable_observation(verdict):
        return None
    obs = verdict.get("observation", {})
    rows, n = obs.get("instances", []), obs.get("observed_count")
    if (obs.get("protocol") != PROTOCOL or obs.get("scope") != "complete"
            or obs.get("mode") != "exact" or obs.get("ambiguous") is not False
            or not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows)
            or type(n) is not int or n != len(rows)
            or obs.get("expected_count") != constraint.target_n
            or validate_grounding(obs, constraint, required=True)):
        return None
    ids = [row.get("id") for row in rows]
    if any(not isinstance(i, str) or not i for i in ids) or len(set(ids)) != len(ids):
        return None
    delta = n - constraint.target_n
    if not delta:
        return None
    def contains_center(a, b):
        x, y = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
        return a[0] <= x <= a[2] and a[1] <= y <= a[3]
    candidates = [row for row in rows if all(
        other is row or not (contains_center(row["bbox"], other["bbox"])
                             or contains_center(other["bbox"], row["bbox"])) for other in rows)]
    return {"observed": n, "target": constraint.target_n, "difference": abs(delta),
            "operation": "remove" if delta > 0 else "add",
            "localizable": delta < 0 or len(candidates) >= delta,
            "candidates": [{"id": row["id"], "reported_box": row["bbox"]} for row in candidates] if delta > 0 else [],
            "basis": "validated_model_inventory_not_independent_detection"}


def repair_focus(verdict, constraint):
    """Only validated model-reported regions; no free instructions or new masks."""
    if not usable_observation(verdict) or verdict.get("constraint_id") != constraint.id:
        return None
    obs = verdict.get("observation", {})
    if obs.get("protocol") not in PROTOCOLS or validate_grounding(obs, constraint, required=False):
        return None
    if constraint.type.value == "count":
        rows = obs.get("witnesses") if obs.get("scope") == "witness" else obs.get("instances", [])
        return {"entity": obs["entity"], "reported_boxes": [row["bbox"] for row in rows]}
    return {role: {"entity": row["entity"], "reported_box": row["bbox"]}
            for role, row in obs["participants"].items()}
