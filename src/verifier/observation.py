"""只校验模型提供的可观察证据，不声称识别了图片，也不新增模型请求。"""

from .state import State
from .grounding import PROTOCOL, validate_grounding, derive_pursuit_checks

CHECKS = {"action": ("roles", "pose", "relation"),
          "spatial": ("roles", "relation"), "attribute": ("property",)}


def issue_category(verdict):
    field = lambda key: verdict.get(key) if isinstance(verdict, dict) else getattr(verdict, key)
    issues = set(field("issues") or [])
    if field("observation_status") == "validated" or (field("observation_status") == "legacy" and not issues):
        return "usable_observation"
    if issues & {"ambiguous_instances", "ambiguous_anchor_integrity", "unidentifiable_instance"} and not issues - {
            "ambiguous_instances", "ambiguous_anchor_integrity", "unidentifiable_instance"}:
        return "visual_uncertainty"
    if any("conflict" in code or code == "indistinguishable_instance_regions" for code in issues):
        return "evidence_conflict"
    return "report_error"


def protocol_blocked(verdicts):
    """No actionable blocking feedback; do not try to repair a response schema."""
    field = lambda v, key: v.get(key) if isinstance(v, dict) else getattr(v, key)
    blockers = [v for v in verdicts if getattr(field(v, "state"), "value", field(v, "state")) != "satisfied"]
    return bool(blockers) and all(issue_category(v) in {"evidence_conflict", "report_error"} for v in blockers)


def validate_observation(verdict, constraint, require_grounding=False):
    v, c = verdict, constraint
    v.observation_status = "invalid"
    obs = v.observation
    if not obs:
        v.issues.append("missing_observation")
        return _uncertain(v)
    derived = obs.get("decision_mode") == "facts"
    if derived:
        issues = derive_pursuit_checks(obs, c)
        if issues:
            v.issues.extend(issues)
            return _uncertain(v)
    elif "decision_mode" in obs:
        v.issues.append("invalid_fact_decision_mode")
        return _uncertain(v)
    if c.type.value == "count":
        scope = obs.get("scope", "complete")  # Absent scope is legacy complete enumeration.
        if scope not in ("complete", "witness") or (scope == "witness" and not c.is_existence):
            v.issues.append("invalid_count_scope")
            return _uncertain(v)
        witness = scope == "witness"
        instances = obs.get("witnesses") if witness else obs.get("instances")
        n = len(instances) if witness and isinstance(instances, list) else obs.get("observed_count")
        ambiguous = obs.get("ambiguous")
        if (type(n) is not int or n < 0 or not isinstance(instances, list) or type(ambiguous) is not bool
                or (witness and ("observed_count" in obs or "instances" in obs))):
            v.issues.append("invalid_count_observation")
            return _uncertain(v)
        ids, locations = [], []
        for item in instances:
            if not isinstance(item, dict) or item.get("identifiable") is not True:
                v.issues.append("unidentifiable_instance")
                return _uncertain(v)
            ids.append(item.get("id"))
            locations.append(item.get("location"))
        if (any(not isinstance(x, str) or not x.strip() for x in ids + locations)
                or len(set(ids)) != len(ids) or len(set(locations)) != len(locations) or n != len(ids)):
            v.issues.append("count_instance_mismatch")
            return _uncertain(v)
        if witness and not n:
            v.issues.append("empty_existence_witness")  # No witness does not establish absence.
            return _uncertain(v)
        if ambiguous and not (c.is_existence and n > 0):
            v.issues.append("ambiguous_instances")
            return _uncertain(v)
        ok = n > 0 if c.is_existence else (n >= c.target_n if c.mode == "at_least" else n == c.target_n)
        obs["scope"], obs["expected_count"], obs["mode"] = scope, c.target_n, c.mode
        expected = State.SAT if ok else State.VIO

    else:
        checks = obs.get("checks")
        required = CHECKS.get(c.type.value, ())
        if not isinstance(checks, list):
            v.issues.append("missing_checks")
            return _uncertain(v)
        by_key = {}
        for check in checks:
            if not isinstance(check, dict) or not isinstance(check.get("key"), str):
                v.issues.append("invalid_check")
                return _uncertain(v)
            key = check["key"]
            if key in by_key:
                v.issues.append("duplicate_check")
                return _uncertain(v)
            by_key[key] = check
        for key in required:
            check = by_key.get(key, {})
            if (check.get("state") not in ("supported", "contradicted", "unclear")
                    or not isinstance(check.get("evidence"), str) or not check["evidence"].strip()):
                v.issues.append("incomplete_checks")
                return _uncertain(v)
        states = [by_key[k]["state"] for k in required]
        expected = (State.VIO if "contradicted" in states else
                    State.UNC if "unclear" in states else State.SAT)
        # 自定义可选线索不能成为必要条件或获得进展加分。
        obs["checks"] = [{**by_key[k], "required": True} for k in required]
    issues = validate_grounding(obs, c, required=require_grounding)
    if issues:
        v.issues.extend(issues)
        return _uncertain(v)
    if obs.get("protocol") == PROTOCOL:
        obs["grounding_status"] = "validated"
    if "invalid_score" in v.issues:
        return _uncertain(v)
    if derived:
        v.state = expected
        v.score = {State.SAT: 1.0, State.VIO: 0.0, State.UNC: 0.5}[expected]
    if v.state is not expected:
        v.issues.append("state_observation_conflict")
        if expected is State.VIO:
            v.state, v.score = State.VIO, 0.0
        else:
            return _uncertain(v)  # 不自动将模型否定结论升级为满足。
    v.observation_status = "validated"
    return v


def _uncertain(v):
    v.state, v.score = State.UNC, 0.5
    return v


def supported_checks(verdict):
    """只有经解析端验证的必需证据可作为进展依据；旧字段缺失表示未知。"""
    if verdict.get("observation_status") != "validated" or verdict.get("issues"):
        return {}
    return {c["key"]: c["state"] for c in verdict.get("observation", {}).get("checks", [])
            if c.get("required") is True and c.get("state") in ("supported", "contradicted", "unclear")}


def target_evidence(verdict):
    """Comparable target facts only; ignore prose, score, URL and image aesthetics."""
    if not verdict or verdict.get("observation_status") != "validated" or verdict.get("issues"):
        return None
    obs = verdict.get("observation", {})
    n, expected = obs.get("observed_count"), obs.get("expected_count")
    if obs.get("mode") in ("exact", "at_least") and type(n) is int and type(expected) is int:
        distance = abs(n - expected) if obs["mode"] == "exact" else max(expected - n, 0)
        return {"constraint_id": verdict["constraint_id"], "protocol": obs.get("protocol", "legacy"), "kind": obs["mode"] + "_count", "target": expected,
                "values": {"distance": -distance}}
    if obs.get("mode") == "exist":
        if obs.get("scope") == "witness" and obs.get("witnesses"):
            present = 1
        elif type(n) is int:
            present = int(n > 0)
        else:
            return None
        return {"constraint_id": verdict["constraint_id"], "protocol": obs.get("protocol", "legacy"), "kind": "exist", "values": {"present": present}}
    checks = supported_checks(verdict)
    if checks:
        return {"constraint_id": verdict["constraint_id"], "protocol": obs.get("protocol", "legacy"), "kind": "checks",
                "values": {k: int(state == "supported") for k, state in sorted(checks.items())}}
    return None


def evidence_dominates(after, before):
    if not after or not before:
        return False
    context = lambda value: {k: v for k, v in value.items() if k != "values"}
    if context(after) != context(before) or set(after["values"]) != set(before["values"]):
        return False
    return (all(after["values"][k] >= v for k, v in before["values"].items()) and
            any(after["values"][k] > v for k, v in before["values"].items()))


def target_change(before, after):
    if not before or not after:
        return {"improved": False, "reason": "missing_target_feedback"}
    a, b = target_evidence(before), target_evidence(after)
    if not a or not b:
        return {"improved": False, "reason": "uncomparable_observation_or_format_recovery"}
    checks_a, checks_b = supported_checks(before), supported_checks(after)
    common = set(checks_a) & set(checks_b)
    lost = sorted(k for k in common if checks_a[k] == "supported" and checks_b[k] != "supported")
    gain = evidence_dominates(b, a)
    result = {"improved": gain, "reason": "check_regression" if lost else "target_evidence_improved" if gain else "no_observed_gain",
              "regressed": bool(lost or evidence_dominates(a, b)),
              "comparable_checks": sorted(common), "lost_checks": lost,
              "supported_delta": sum(checks_b[k] == "supported" for k in common) - sum(checks_a[k] == "supported" for k in common)}
    if a["kind"] == b["kind"] and a["kind"] in ("exact_count", "at_least_count") and a.get("target") == b.get("target"):
        result["distance_delta"] = b["values"]["distance"] - a["values"]["distance"]
    return result
