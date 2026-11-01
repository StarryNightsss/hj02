import argparse

from src.core.config import load as load_cfg, root
from src.core.rundir import find_runs
from src.eval.report import build_report, load_trajectories


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", nargs="*", default=[],
                    help="实验名（取最新一次）或完整目录名")
    ap.add_argument("--baseline", default=None, help="归一化增量的参照实验名")
    args = ap.parse_args()

    cfg = load_cfg()
    base = root(cfg.runs.dir)
    resolved = find_runs(base, args.runs)
    if not resolved:
        print("没有可用的轨迹：检查 outputs/runs/ 下是否有非空 run")
        return

    runs = {name: load_trajectories(path) for name, path in resolved.items()}
    runs = {k: v for k, v in runs.items() if v}
    ref = None
    if args.baseline:
        ref = next((k for k in runs if k == args.baseline or k.endswith("_" + args.baseline)),
                   None)

    rows = build_report(runs, out_dir=root("outputs/tables"), baseline=ref)
    if not rows:
        print("没有可用的轨迹")
        return
    for r in rows:
        print(r)
    print("table: outputs/tables/summary.csv")


if __name__ == "__main__":
    main()
