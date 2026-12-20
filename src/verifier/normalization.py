"""Derive missing metadata from checked declarations, never from guessed pixels."""
from copy import deepcopy

from .grounding import PROTOCOL, PURSUIT, _anchor_issue, _entity_matches, member_summary, action_member_checks


def record_normalization(verdict, field, before, after, reason):
    verdict.corrections.append({"kind": "normalization", "field": field,
                               "before": deepcopy(before), "after": deepcopy(after), "reason": reason})


def normalize_local(verdict, constraint):
    obs = verdict.observation
    if obs.get("protocol") != PROTOCOL:
        return
    if constraint.type.value == "count" and obs.get("decision_mode") == "observe":
        rows = obs.get("instances")
        if obs.get("scope", "complete") == "complete" and isinstance(rows, list) and "observed_count" not in obs:
            obs["observed_count"] = len(rows)
            record_normalization(verdict, "observed_count", None, len(rows), "enumeration_length")
        return
    roles = {"subject": (constraint.subject, constraint.subject_id)}
    if constraint.type.value == "spatial":
        roles["reference"] = (constraint.reference, constraint.reference_id)
    elif constraint.type.value == "action" and constraint.action_object:
        roles["object"] = (constraint.action_object, constraint.object_id)
    participants = obs.get("participants")
    if not isinstance(participants, dict) or set(participants) != set(roles):
        return
    if any(_anchor_issue(participants[role]) or not _entity_matches(participants[role].get("entity"), label, eid)
           for role, (label, eid) in roles.items()):
        return
    # Some clients overgeneralize the pursuit-only tag to ordinary checks.
    # Remove only this redundant tag, never evidence, judgments or pursuit facts.
    checks = obs.get("checks")
    allowed = {"attribute": {"property"}, "spatial": {"roles", "relation"}}
    if (constraint.type.value in allowed and obs.get("decision_mode") == "facts"
            and isinstance(checks, list) and checks
            and all(isinstance(row, dict) and row.get("key") in allowed[constraint.type.value] for row in checks)
            and not any(key in obs for key in ("facts", "members", "instances", "observed_count"))
            and not any("members" in anchor for anchor in participants.values())):
        del obs["decision_mode"]
        record_normalization(verdict, "decision_mode", "facts", None, "redundant_mode_on_check_report")
    before_checks = deepcopy(obs.get("checks"))
    verdict.issues.extend(action_member_checks(obs, constraint))
    if before_checks != obs.get("checks"):
        record_normalization(verdict, "checks", before_checks, obs["checks"], "action_member_aggregation")
    pursuit = constraint.type.value == "action" and constraint.action_verb.strip().lower() in PURSUIT and constraint.action_object
    if pursuit:
        summary, issues = member_summary(participants)
        if not issues and ("facts" not in obs or isinstance(obs["facts"], dict)):
            facts = obs.setdefault("facts", {})
            for key, value in summary.items():
                if key not in facts:
                    facts[key] = value
                    record_normalization(verdict, "facts." + key, None, value, "member_aggregation")
    checks = obs.get("checks")
    if (constraint.type.value == "attribute" and constraint.params.get("attr") == "pose"
            and isinstance(checks, list) and all(isinstance(row, dict) for row in checks)):
        poses = [row for row in checks if row.get("key") == "pose"]
        properties = [row for row in checks if row.get("key") == "property"]
        if poses and properties:
            # Two explicit judgments must not be collapsed or silently discarded.
            verdict.issues.append("ambiguous_pose_property_checks")
        elif len(poses) == 1:
            poses[0]["key"] = "property"
            record_normalization(verdict, "checks.key", "pose", "property", "pose_attribute_check_alias")
    if (constraint.type.value in {"spatial", "action"} and obs.get("decision_mode") != "facts"
            and isinstance(checks, list) and all(isinstance(row, dict) for row in checks)
            and not any(row.get("key") == "roles" for row in checks)):
        row = {"key": "roles", "state": "supported", "basis": ["role_assignment"], "anchors": list(roles),
               "evidence": "Reported entity IDs match frozen role bindings; not independent pixel confirmation."}
        checks.insert(0, row)
        record_normalization(verdict, "checks.roles", None, row, "checked_entity_bindings")
