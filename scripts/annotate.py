import argparse
import csv
import os

from src.core.config import load as load_cfg, root
from src.core.rundir import find_runs
from src.eval.metrics import final_verdicts
from src.eval.loader import load_trajectories


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exp", required=True, help="实验名（取最新一次）或完整目录名")
    ap.add_argument("--limit", type=int, default=40)
    args = ap.parse_args()

    cfg = load_cfg()
    base = root(cfg.runs.dir)
    resolved = find_runs(base, [args.exp])
    if not resolved:
        raise SystemExit(f"找不到实验 {args.exp}")
    run_dir = next(iter(resolved.values()))
    trajs = load_trajectories(run_dir)

    out = os.path.join(run_dir, "humancheck.csv")
    seen = 0
    with open(out, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["prompt_id", "image_url", "image_local", "constraint_id",
                    "constraint_text", "judge_state", "human_state", "note"])
        for t in trajs:
            cmap = {c["id"]: c["text"] for c in t.get("constraints", [])}
            for v in final_verdicts(t):
                w.writerow([t["prompt_id"], t.get("final_image", ""),
                            t.get("final_local", ""), v["constraint_id"],
                            cmap.get(v["constraint_id"], ""), v["state"], "", ""])
                seen += 1
                if seen >= args.limit:
                    break
            if seen >= args.limit:
                break
    print(f"human check csv: {os.path.relpath(out, root())}")


if __name__ == "__main__":
    main()
