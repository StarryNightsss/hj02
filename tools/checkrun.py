"""Validate final references and image-attempt budgets for every task in a run."""
import argparse
from pathlib import Path

from src.core.config import root
from src.core.rundir import find_runs
from src.data.taskset import constraint_signature
from src.eval.loader import load_trajectories
from src.verifier.acceptance import final_selection


def check_trajectory(row):
    problems = []
    selected = final_selection(row.get("constraints", []), row.get("rounds", []), row.get("final_image", ""))
    for key in ("accepted", "selected_round_id", "final_verdicts"):
        if key in row and row[key] != selected[key]:
            problems.append(f"final selection mismatch: {key}")
    provenance = row.get("provenance", {})
    expected = provenance.get("constraints_sha256")
    if expected and expected != constraint_signature(row.get("constraints", [])):
        problems.append("constraint signature mismatch")
    cap = provenance.get("experiment_protocol", {}).get("image_budget")
    used = row.get("ledger", {}).get("exec", 0)
    if cap is not None and (type(used) is not int or used < 0 or used > cap):
        problems.append("image budget exceeded or invalid")
    starts = [event for event in row.get("events", []) if event.get("event") == "image_started"]
    if cap is not None and len(starts) != used:
        problems.append("image attempts do not match ledger")
    return problems


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", help="Run directory or experiment name")
    args = parser.parse_args(argv)
    directory = Path(args.run)
    if not directory.is_dir():
        resolved = find_runs(root("outputs/runs"), [args.run])
        if not resolved:
            parser.error("Run not found")
        directory = Path(next(iter(resolved.values())))
    rows = load_trajectories(directory)
    if not rows:
        raise SystemExit("No trajectories")
    failures = {row.get("prompt_id", "?"): errors for row in rows if (errors := check_trajectory(row))}
    for task, errors in failures.items():
        print(task, "; ".join(errors))
    print(f"checked {len(rows)} tasks; failed={len(failures)}")
    raise SystemExit(bool(failures))


if __name__ == "__main__":
    main()
