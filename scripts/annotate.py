import argparse
import csv
import os

from src.core.config import load as load_cfg, root
from src.eval.metrics import final_verdicts
from src.eval.report import load_trajectories


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exp", required=True)
    ap.add_argument("--limit", type=int, default=40)
    args = ap.parse_args()
    cfg = load_cfg()
    base = root(f"{cfg.runs.dir}/{args.exp}")
    trajs = load_trajectories(base)
    out = os.path.join(base, "humancheck.csv")
    seen = 0
    with open(out, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["prompt_id", "image", "constraint_id", "constraint_text",
                    "judge_state", "human_state", "note"])
        for t in trajs:
            cmap = {c["id"]: c["text"] for c in t.get("constraints", [])}
            for v in final_verdicts(t):
                w.writerow([t["prompt_id"], t.get("final_image", ""), v["constraint_id"],
                            cmap.get(v["constraint_id"], ""), v["state"], "", ""])
                seen += 1
                if seen >= args.limit:
                    break
            if seen >= args.limit:
                break
    print(f"human check csv: {out}")


if __name__ == "__main__":
    main()
