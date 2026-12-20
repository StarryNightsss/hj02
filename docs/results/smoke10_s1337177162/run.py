"""One ten-task batch, four methods, bounded independent task processes."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess
import sys
from threading import Lock
import time


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    directory = Path(__file__).resolve().parent
    (directory / "logs").mkdir(exist_ok=True)
    project = directory.parents[2]
    setup = json.loads((directory / "setup.json").read_text(encoding="utf-8"))
    jobs = [{**item, "status": "pending"} for item in setup["items"]]
    for job in jobs:
        job["command"] = [sys.executable, "-u", "-m", "scripts.run", "--taskset", setup["taskset"],
                          "--method", job["method"], "--id", job["id"], "--exp", job["exp"]]
    if args.dry_run:
        print(json.dumps({"jobs": len(jobs), "max_workers": setup["max_workers"],
                          "methods": setup["methods"], "sample_ids": [s["id"] for s in setup["samples"]]}))
        return
    state = directory / "jobs.json"
    with state.open("x", encoding="utf-8") as stream:
        json.dump(jobs, stream, indent=2)
    lock = Lock()

    def checkpoint():
        temp = directory / "jobs.json.tmp"
        temp.write_text(json.dumps(jobs, indent=2), encoding="utf-8")
        temp.replace(state)

    def run_job(job):
        with lock:
            if list((project / "outputs/runs").glob("*_" + job["exp"])):
                job["status"] = "skipped_existing_run"
                checkpoint()
                return
            job["status"] = "running"
            checkpoint()
            print("Starting", job["method"], job["id"], flush=True)
        started = time.monotonic()
        try:
            with (directory / "logs" / (job["method"] + "_" + job["id"] + ".log")).open("wb") as log:
                process = subprocess.Popen(job["command"], cwd=project, stdout=log, stderr=subprocess.STDOUT)
                try:
                    process.wait(timeout=setup["per_task_wall_timeout_seconds"])
                    result = {"status": "completed" if process.returncode == 0 else "process_failed",
                              "exit_code": process.returncode}
                except subprocess.TimeoutExpired:
                    subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], check=False,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    process.wait(timeout=10)
                    result = {"status": "wall_timeout", "usage_unknown": True}
        except Exception as exc:
            result = {"status": "runner_error", "error_type": type(exc).__name__, "usage_unknown": True}
        with lock:
            job.update(result, seconds=round(time.monotonic() - started, 2),
                       run_directories=[str(p.relative_to(project)) for p in
                                        sorted((project / "outputs/runs").glob("*_" + job["exp"]))])
            checkpoint()
            print("Finished", job["method"], job["id"], job["status"], job["seconds"], flush=True)

    for method in setup["methods"]:
        with ThreadPoolExecutor(max_workers=setup["max_workers"]) as pool:
            list(pool.map(run_job, [job for job in jobs if job["method"] == method]))
        print("Method finished", method, flush=True)


if __name__ == "__main__":
    main()
