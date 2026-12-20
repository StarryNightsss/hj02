"""Run each explicitly selected failed task once, with a wall-clock limit."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import time


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    directory = Path(__file__).resolve().parent
    (directory / "logs").mkdir(exist_ok=True)
    project = directory.parents[2]
    setup = json.loads((directory / "setup.json").read_text(encoding="utf-8"))
    jobs = []
    for item in setup["items"]:
        command = [sys.executable, "-u", "-m", "scripts.run", "--taskset", setup["taskset"],
                   "--method", item["method"], "--id", item["id"], "--exp", item["exp"]]
        jobs.append({**item, "command": command, "status": "pending"})
    if args.dry_run:
        for job in jobs:
            print(" ".join(job["command"]))
        return
    # Never replay the paid batch accidentally, including after an interruption.
    state = directory / "jobs.json"
    with state.open("x", encoding="utf-8") as f:
        json.dump(jobs, f, indent=2)
    def checkpoint():
        temp = directory / "jobs.json.tmp"
        temp.write_text(json.dumps(jobs, indent=2), encoding="utf-8")
        temp.replace(state)
    for job in jobs:
        if list((project / "outputs/runs").glob("*_" + job["exp"])):
            job["status"] = "skipped_existing_run"
            checkpoint()
            continue
        job["status"] = "running"
        checkpoint()
        print("Starting", job["method"], job["id"], flush=True)
        started = time.monotonic()
        with (directory / "logs" / (job["method"] + "_" + job["id"] + ".log")).open("wb") as log:
            process = subprocess.Popen(job["command"], cwd=project, stdout=log, stderr=subprocess.STDOUT)
            try:
                process.wait(timeout=setup["per_task_wall_timeout_seconds"])
                job.update(status="completed" if process.returncode == 0 else "process_failed",
                           exit_code=process.returncode)
            except subprocess.TimeoutExpired:
                # This PID is the just-created task process; include its venv child.
                subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
                process.wait(timeout=10)
                job.update(status="wall_timeout", usage_unknown=True)
        job["seconds"] = round(time.monotonic() - started, 2)
        job["run_directories"] = [str(p.relative_to(project)) for p in
            sorted((project / "outputs/runs").glob("*_" + job["exp"]))]
        checkpoint()
        print("Finished", job["method"], job["id"], job["status"], job["seconds"], flush=True)


if __name__ == "__main__":
    main()
