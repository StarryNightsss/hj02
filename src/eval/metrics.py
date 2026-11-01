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


def final_verdicts(t):
    """取最终交付的那张图对应的判定。

    预算耗尽时 final_image 会回退到历史里最好的一轮，此时 rounds[-1] 是被丢弃的那张，
    直接取它会把分数算到错的图上。优先按 final_image 反查，查不到再退 rounds[-1]。
    """
    rounds = t.get("rounds") or []
    if not rounds:
        return []
    final = t.get("final_image")
    if final:
        for r in rounds:
            if r.get("image") == final:
                return r.get("verdicts") or []
    return rounds[-1].get("verdicts") or []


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
        if not t.get("rounds"):
            continue
        a = atomicity_of(t)
        b = buckets.setdefault(a, [0, 0])
        b[1] += 1
        if prompt_ok(final_verdicts(t)):
            b[0] += 1
    return {a: round(ok / cnt, 4) for a, (ok, cnt) in sorted(buckets.items())}


def aggregate(trajs):
    trajs = [t for t in trajs if t.get("rounds")]
    n = max(len(trajs), 1)
    prompt_rate = sum(1 for t in trajs if prompt_ok(final_verdicts(t))) / n
    sat, total = {}, {}
    for t in trajs:
        for typ, (s, cnt) in type_stats(final_verdicts(t), t["constraints"]).items():
            sat[typ] = sat.get(typ, 0) + s
            total[typ] = total.get(typ, 0) + cnt
    types = {t: sat[t] / total[t] for t in total}
    return {"n": len(trajs), "prompt_rate": round(prompt_rate, 4),
            "types": {t: round(v, 4) for t, v in types.items()},
            "atomicity": atomicity_buckets(trajs)}
