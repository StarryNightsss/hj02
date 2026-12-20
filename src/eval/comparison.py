"""Explicit comparison eligibility; missing provenance never means equivalence."""

from ..core.provenance import collect_provenance, digest_json, redact
from ..data.taskset import constraint_signature


def experiment_protocol(cfg, taskset_sha256, method):
    from ..editing.local_editor import settings
    provenance = collect_provenance()
    common = {"version": 1, "taskset_sha256": taskset_sha256,
              "generator": redact(dict(cfg.generator)), "judge": redact(dict(cfg.judge)),
              "director": redact(dict(cfg.get("director", cfg.judge))),
              "quality": dict(cfg.agent.get("quality", {})),
              "local_edit_execution_version": 2,
              "image_budget_unit": "request_attempt_including_failed_retry",
              "observation_protocol": "grounded-v2",
              "skills_sha256": provenance["skills_sha256"],
              "source_sha256": provenance["source_sha256"]}
    return {"common": common, "common_sha256": digest_json(common), "method": method,
            "baseline_sampling": ("until_success_or_budget" if cfg.baseline.get("stop_on_success", False)
                                  else "fixed_budget") if method == "b1" else None,
            "editing_policy": settings(cfg.agent.get("local_edit", {})),
            "image_budget": 1 if method == "b0" else int(cfg.agent.budget)}


def compare_runs(reference, candidate):
    policy_pairs = []
    run_policy_pairs = []
    legacy_policy_seen = False
    def identities(rows):
        return [(row.get("prompt_id"), row.get("prompt")) for row in rows]
    left, right = identities(reference), identities(candidate)
    if (not left or not right or not all(pid and prompt for pid, prompt in left + right)
            or len(set(left)) != len(left) or len(set(right)) != len(right) or set(left) != set(right)):
        return {"comparable": False, "status": "unmatched_or_duplicate_tasks"}
    paired = {row["prompt_id"]: row for row in reference}
    for row in candidate:
        other = paired[row["prompt_id"]]
        try:
            if constraint_signature(row.get("constraints", [])) != constraint_signature(other.get("constraints", [])):
                return {"comparable": False, "status": "constraint_mismatch"}
        except (KeyError, TypeError, ValueError):
            return {"comparable": False, "status": "invalid_constraints"}
        a, b = other.get("provenance", {}), row.get("provenance", {})
        for key in ("initial_source", "initial_image_sha256", "initial_image_reference_sha256"):
            default = "generated" if key == "initial_source" else None
            if a.get(key, default) != b.get(key, default):
                return {"comparable": False, "status": "initial_protocol_mismatch"}
        protocols = [a.get("experiment_protocol"), b.get("experiment_protocol")]
        if not all(protocols):
            return {"comparable": False, "status": "legacy_unverified_protocol"}
        x, y = protocols
        has_policy = ["editing_policy" in p for p in protocols]
        if any(has_policy) or any(p.get("common", {}).get("local_edit_execution_version") for p in protocols):
            if legacy_policy_seen:
                return {"comparable": False, "status": "mixed_editing_policies"}
            if not all(isinstance(p.get("editing_policy"), dict) for p in protocols):
                return {"comparable": False, "status": "missing_editing_policy"}
            from ..editing.local_editor import settings
            try:
                pair = {"reference": settings(x["editing_policy"]), "candidate": settings(y["editing_policy"])}
            except (TypeError, ValueError):
                return {"comparable": False, "status": "invalid_editing_policy"}
            if pair not in run_policy_pairs:
                run_policy_pairs.append(pair)
            if len(run_policy_pairs) > 1:
                return {"comparable": False, "status": "mixed_editing_policies"}
            if pair["reference"] != pair["candidate"] and pair not in policy_pairs:
                policy_pairs.append(pair)
        elif run_policy_pairs:
            return {"comparable": False, "status": "mixed_editing_policies"}
        else:
            legacy_policy_seen = True
        if any(not p.get("common") or p.get("common_sha256") != digest_json(p["common"]) for p in protocols):
            return {"comparable": False, "status": "invalid_protocol_signature"}
        if x["common_sha256"] != y["common_sha256"]:
            return {"comparable": False, "status": "experiment_protocol_mismatch"}
        for protocol in protocols:
            cap = protocol.get("image_budget")
            if type(cap) is not int or cap < 1 or (protocol.get("method") == "b0" and cap != 1):
                return {"comparable": False, "status": "invalid_budget_protocol"}
        if x.get("method") != "b0" and y.get("method") != "b0" and x["image_budget"] != y["image_budget"]:
            return {"comparable": False, "status": "budget_protocol_mismatch"}
        for trajectory, protocol in ((other, x), (row, y)):
            if trajectory.get("ledger", {}).get("exec", 0) > protocol["image_budget"]:
                return {"comparable": False, "status": "budget_exceeded"}
    result = {"comparable": True, "status": "matched_tasks", "tasks": len(left)}
    if policy_pairs:
        result["editing_policy_interventions"] = policy_pairs
    return result
