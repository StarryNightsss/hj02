"""Run b0, b1, rule or loop against an existing frozen taskset."""
import argparse

from src.core.config import load, root
from src.experiment import run_experiment


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default="config/config.yaml")
    parser.add_argument("--taskset", required=True, help="Prepared taskset directory")
    parser.add_argument("--method", choices=["b0", "b1", "rule", "loop"], required=True)
    parser.add_argument("--exp", required=True)
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--id", help="Select one existing task ID")
    parser.add_argument("--generator", choices=["seedream", "qwenimage"])
    initial = parser.add_mutually_exclusive_group()
    initial.add_argument("--initial-image", default="")
    initial.add_argument("--initial-trajectory", default="")
    args = parser.parse_args(argv)
    directory = run_experiment(load(args.config), root(args.taskset), args.method, args.exp,
                               limit=args.limit, task_id=args.id, generator=args.generator,
                               initial_image=args.initial_image, initial_trajectory=args.initial_trajectory)
    print(f"done: {directory}")


if __name__ == "__main__":
    main()
