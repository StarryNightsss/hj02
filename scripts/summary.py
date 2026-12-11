import argparse
import time

from src.core.config import load as load_cfg, root
from src.core.rundir import find_runs
from src.eval.report import build_report
from src.eval.loader import load_trajectories


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", nargs="*", default=[],
                    help="实验名（取最新一次）或完整目录名")
    ap.add_argument("--baseline", default=None, help="归一化增量的参照实验名")
    ap.add_argument("--out", default=None, help="报告目录；默认创建独立比较目录")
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

    if args.baseline and ref is None:
        ap.error("指定的 baseline 没有可用轨迹")
    outdir = root(args.out or f"outputs/tables/comparison_{time.time_ns()}")
    rows = build_report(runs, out_dir=outdir, baseline=ref)
    if not rows:
        print("没有可用的轨迹")
        return
    for r in rows:
        print(r)
    print(f"table: {outdir}/summary.csv")


if __name__ == "__main__":
    main()
