def prompt_ok(verdicts):
    return bool(verdicts) and all(v["state"] == "satisfied" for v in verdicts)


def type_stats(verdicts, constraints):
    cmap = {c["id"]: c.get("type", "?") for c in constraints}
    stats = {}
    for v in verdicts:
        t = cmap.get(v["constraint_id"], "?")
        s = stats.setdefault(t, [0, 0])
        s[1] += 1
        if v["state"] == "satisfied":
            s[0] += 1
    return stats


def resolve_final(t):
    """Resolve explicit references strictly; legacy URL lookup must be unique."""
    from ..verifier.acceptance import assess
    rows = t.get("rounds") or []
    selected = t.get("selected_round_id")
    if selected is not None:
        matches = [r for i, r in enumerate(rows) if r.get("round_id", f"round_{i}") == selected]
        if len(matches) != 1:
            return [], "selected_round_missing_or_duplicate"
    else:
        matches = [r for r in rows if t.get("final_image") and r.get("image") == t["final_image"]]
        if len(matches) != 1:
            return [], "legacy_final_image_missing_or_ambiguous"
    row = matches[0]
    if row.get("verified") is False or row.get("image") != t.get("final_image"):
        return [], "selected_image_mismatch_or_unverified"
    verdicts = row.get("verdicts") or []
    if "final_verdicts" in t and t["final_verdicts"] != verdicts:
        return [], "final_verdicts_mismatch"
    validation = assess(t.get("constraints"), verdicts)
    if not validation.complete:
        return [], validation.reason
    if "final_validation" in t and t["final_validation"] != validation.to_dict():
        return [], "final_validation_mismatch"
    return verdicts, "ok"


def final_verdicts(t):
    return resolve_final(t)[0]


def atomicity_of(t):
    """prompt 的原子性：优先用 benchmark 标注，其次看 atom 数，最后退回约束条数。"""
    a = t.get("atom_count")
    if isinstance(a, int) and a > 0:
        return a
    atoms = t.get("atoms")
    if isinstance(atoms, list) and atoms:
        return len(atoms)
    return len(t.get("constraints") or [])


def atomicity_buckets(trajs):
    """按原子性分桶统计 prompt_rate（对应 EPIC 的 accuracy-by-atomicity）。"""
    buckets = {}
    for t in trajs:
        a = atomicity_of(t)
        b = buckets.setdefault(a, [0, 0])
        b[1] += 1
        if prompt_ok(final_verdicts(t)):
            b[0] += 1
    return {a: round(ok / cnt, 4) for a, (ok, cnt) in sorted(buckets.items())}


def aggregate(trajs):
    trajs = list(trajs)
    n = len(trajs)
    resolved = [(t, *resolve_final(t)) for t in trajs]
    valid = [(t, v) for t, v, reason in resolved if reason == "ok"]
    successes = sum(prompt_ok(v) for _, v in valid)
    sat, total = {}, {}
    for t, verdicts in valid:
        for typ, (s, cnt) in type_stats(verdicts, t.get("constraints", [])).items():
            sat[typ] = sat.get(typ, 0) + s
            total[typ] = total.get(typ, 0) + cnt
    errors = [{"prompt_id": t.get("prompt_id"), "reason": reason} for t, _, reason in resolved if reason != "ok"]
    execution_failures = sum(t.get("stop_reason") in ("error", "parse_failed", "generate_failed", "verify_failed", "observation_invalid") for t in trajs)
    return {"n": n, "valid_n": len(valid), "invalid_n": n - len(valid),
            "prompt_rate": round(successes / n, 4) if n else 0.0,
            "valid_prompt_rate": round(successes / len(valid), 4) if valid else None,
            "failure_rate": round((n - len(valid)) / n, 4) if n else 0.0,
            "type_rate_basis": "valid_final_verdicts_only",
            "execution_failure_n": execution_failures,
            "types": {t: round(sat[t] / total[t], 4) for t in total},
            "atomicity": atomicity_buckets(trajs), "reference_errors": errors}
