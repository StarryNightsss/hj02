import argparse
import os

from src.core.config import load as load_cfg, root
from src.eval.report import build_report, load_trajectories


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", nargs="*", default=[])
    args = ap.parse_args()
    cfg = load_cfg()
    base = root(cfg.runs.dir)
    if args.runs:
        names = args.runs
    else:
        names = [d for d in sorted(os.listdir(base))
                 if os.path.isdir(os.path.join(base, d, "trajectories"))
                 and os.listdir(os.path.join(base, d, "trajectories"))]
    runs = {n: load_trajectories(os.path.join(base, n)) for n in names}
    rows = build_report(runs, out_dir=root("outputs/tables"))
    if not rows:
        print("没有可用的轨迹：检查 outputs/runs/ 下是否有非空 run")
        return
    for r in rows:
        print(r)
    print("table: outputs/tables/summary.csv")


if __name__ == "__main__":
    main()
