"""Rejudge one saved initial image; never generate or edit images."""

import argparse
from datetime import datetime
import json
from pathlib import Path

from src.core.config import load, root
from src.core.ledger import Ledger
from src.core.llm import build_chat
from src.core.provenance import digest_file
from src.core.retry import retry_call
from src.data.taskset import constraints_from_record, constraint_signature
from src.verifier.judge import VLMJudge, redact_response


DEFAULT_RUN = "outputs/runs/20261220-125502_loop_s2026_retry_ge2_0423"


def load_initial(trajectory):
    trajectory = Path(trajectory).resolve()
    data = json.loads(trajectory.read_text(encoding="utf-8"))
    initial = next(r for r in data["rounds"] if r["round_no"] == 0)
    # Use the saved image, never a signed URL that may have expired.
    image = (trajectory.parent.parent / initial["local"]).resolve()
    if not image.is_file():
        raise FileNotFoundError("Saved initial image not found")
    record = {"constraints": data["constraints"],
              "constraints_sha256": constraint_signature(data["constraints"])}
    constraints = constraints_from_record(record)
    return data, initial, image, constraints


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default="config/config.yaml")
    parser.add_argument("--trajectory", default=DEFAULT_RUN + "/trajectories/ge2_0423.json")
    parser.add_argument("--output", help="New output directory; existing directories are refused")
    parser.add_argument("--format-repair", action="store_true",
                        help="Allow one shared repair call for report syntax, schema or observation errors")
    args = parser.parse_args(argv)
    cfg = load(args.config)
    data, initial, image, constraints = load_initial(root(args.trajectory))
    chat = build_chat(cfg)
    ledger = Ledger()
    chat.ledger = ledger
    judge = VLMJudge(chat, format_repair_retries=int(args.format_repair))
    output = Path(root(args.output)) if args.output else Path(root(
        "outputs", "rejudge", datetime.now().strftime("%Y%m%d-%H%M%S-%f") + "_" + data["prompt_id"]))
    output.mkdir(parents=True, exist_ok=False)
    report = {"prompt_id": data["prompt_id"], "prompt": data["prompt"],
              "source_trajectory": str(Path(root(args.trajectory)).resolve()),
              "image": str(image), "image_sha256": digest_file(image),
              "constraints": [c.to_dict() for c in constraints],
              "judge": dict(cfg.judge), "format_repair": args.format_repair,
              "old_verdicts": redact_response(initial["verdicts"]), "status": "running"}
    print(f"Rejudging {data['prompt_id']}, round 0, {len(constraints)} constraints")
    print(f"Model: {chat.model}; maximum API calls: {2 if args.format_repair else 1}")
    try:
        # Own the retry boundary so transient failures cannot cause hidden calls.
        verdicts = retry_call(judge.verify, str(image), constraints, attempts=1)
        report.update(status="completed", verdicts=redact_response([v.to_dict() for v in verdicts]))
        report["invalid_observations"] = [v.constraint_id for v in verdicts
                                           if v.observation_status == "invalid"]
        if report["invalid_observations"]:
            print("WARNING: invalid judge observations; uncertain may reflect report errors, not image uncertainty")
        for attempt in judge.traces[-1]["attempts"]:
            if attempt.get("output_schema_errors"):
                print("Output schema errors: " + ", ".join(attempt["output_schema_errors"]))
        old = {v["constraint_id"]: v["state"] for v in initial["verdicts"]}
        for verdict in verdicts:
            print(f"{verdict.constraint_id}: {old.get(verdict.constraint_id)} -> {verdict.state.value}")
    except Exception as exc:
        report.update(status="failed", error_type=type(exc).__name__)
        print(f"Judge failed: {type(exc).__name__}; no retry")
    finally:
        report.update(ledger=ledger.summary(), traces=judge.traces)
        (output / "result.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"Result: {output / 'result.json'}")
    return 0 if report["status"] == "completed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
