import csv
import json
import os

from .cost import aggregate_cost
from .metrics import aggregate

BASE_COLUMNS = ["run", "n", "prompt_rate", "exec", "calls", "in_tokens", "out_tokens", "secs",
                "exec_avg", "calls_avg", "in_tokens_avg", "out_tokens_avg", "secs_avg"]


def load_trajectories(run_dir):
    d = os.path.join(run_dir, "trajectories")
    trajs = []
    if os.path.isdir(d):
        for fn in sorted(os.listdir(d)):
            if fn.endswith(".json"):
                with open(os.path.join(d, fn), encoding="utf-8") as f:
                    trajs.append(json.load(f))
    return trajs


def efficiency(baseline_rate, row):
    """相对基线的归一化增益：每单位成本换来多少 prompt 级提升。"""
    delta = (row.get("prompt_rate", 0.0) or 0.0) - (baseline_rate or 0.0)
    execs = row.get("exec") or 0
    calls = row.get("calls") or 0
    ktok = ((row.get("in_tokens") or 0) + (row.get("out_tokens") or 0)) / 1000.0
    return {
        "dP": round(delta, 4),
        "dP_per_exec": round(delta / execs, 4) if execs else 0.0,
        "dP_per_call": round(delta / calls, 4) if calls else 0.0,
        "dP_per_kTok": round(delta / ktok, 4) if ktok else 0.0,
    }


def build_report(runs, out_dir="outputs/tables", baseline=None):
    """生成 summary.csv。

    baseline：作为归一化增量的参照 run 名（通常是 B0）。
    为 None 时取首个 run。
    """
    os.makedirs(out_dir, exist_ok=True)
    rows, fields = [], list(BASE_COLUMNS)
    for name, trajs in runs.items():
        if not trajs:
            continue
        m, c = aggregate(trajs), aggregate_cost(trajs)
        row = {"run": name, "n": m["n"], "prompt_rate": m["prompt_rate"]}
        row.update({f"type_{k}": v for k, v in m["types"].items()})
        row.update({f"atom{a}": v for a, v in m["atomicity"].items()})
        row.update(c)
        rows.append(row)

    if not rows:
        _write(out_dir, fields, rows)
        return rows

    ref_name = baseline if baseline in runs else rows[0]["run"]
    ref_rate = next(r["prompt_rate"] for r in rows if r["run"] == ref_name)
    for r in rows:
        if r["run"] == ref_name:
            continue
        r.update(efficiency(ref_rate, r))

    for r in rows:
        for k in r:
            if k not in fields:
                fields.append(k)
    _write(out_dir, fields, rows)
    return rows


def _write(out_dir, fields, rows):
    path = os.path.join(out_dir, "summary.csv")
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=fields, restval="")
        w.writeheader()
        w.writerows(rows)
