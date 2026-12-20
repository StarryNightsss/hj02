"""Restore one interrupted rule edit, preserving paid attempts and verified history."""
from copy import deepcopy
from dataclasses import dataclass, fields
import json
from pathlib import Path
import time

from ..core.ledger import Ledger
from ..core.provenance import digest_file
from ..data.taskset import constraints_from_record, safe_id
from ..runstate import Round, Workspace


@dataclass
class RuleCheckpoint:
    workspace: Workspace
    source: Path
    parent: str
    action: dict
    instruction: str
    receipt: Path | None
    source_ledger: dict


def load_rule_checkpoint(path):
    source = Path(path).resolve()
    data = json.loads(source.read_text(encoding="utf-8"))
    if (data.get("mode") != "rule" or data.get("accepted")
            or data.get("stop_reason") not in {"generate_failed", "resume_edit_failed"}):
        raise ValueError("Only a failed rule edit can be resumed")
    safe_id(data["prompt_id"])
    failed = [e for e in data["events"] if e["event"] == "image_failed"][-1]
    started = [e for e in data["events"] if e["event"] == "image_started"]
    request = started[-1]
    transition = data["transitions"][-1]
    if (request.get("operation") != "edit" or failed.get("attempt") != request.get("attempt")
            or not failed.get("error", {}).get("retryable")
            or transition.get("status") != "failed" or transition["action"].get("kind") != "edit"):
        raise ValueError("Last operation is not a retryable failed edit")
    prior = data["ledger"]
    budget = data["config"]["budget"]
    if (type(prior.get("exec")) is not int or prior["exec"] != len(started)
            or prior["exec"] != request["attempt"] or prior["exec"] >= budget):
        raise ValueError("No remaining shared image budget or inconsistent checkpoint")
    constraints = constraints_from_record({"constraints": data["constraints"],
        "constraints_sha256": data["provenance"]["constraints_sha256"]})
    root = source.parent.parent
    images = {}
    restored_rounds = []
    allowed = {f.name for f in fields(Round)}
    for row in data["rounds"]:
        local = (root / row.get("local", "")).resolve()
        if not row.get("local") or not local.is_relative_to(root.resolve()) or not local.is_file():
            raise ValueError("A saved verified image is missing; refusing remote regeneration")
        images[row["image"]] = str(local)
        restored_rounds.append(Round(**{k: deepcopy(v) for k, v in row.items() if k in allowed}))
    for row in restored_rounds:
        row.image = images[row.image]
        row.parent_image = images.get(row.parent_image, row.parent_image)
    parent = images.get(transition["input_image"])
    if parent is None:
        raise ValueError("Failed request has no saved verified parent")
    arguments = request.get("arguments", [])
    if len(arguments) != 2 or not all(isinstance(a, str) and a for a in arguments):
        raise ValueError("Original edit arguments were not saved")
    receipt = None
    context = Path(arguments[0])
    if context.name == "context.png" and (context.parent / "receipt.json").is_file():
        receipt = (context.parent / "receipt.json").resolve()
        if not receipt.is_relative_to(root.resolve()):
            raise ValueError("Receipt is outside the source run")
        local = json.loads(receipt.read_text(encoding="utf-8"))
        if local.get("executed_instruction") != arguments[1]:
            raise ValueError("Receipt and failed request instructions differ")
    ledger = Ledger()
    for key in ("exec", "calls", "in_tokens", "out_tokens", "token_usage_complete"):
        setattr(ledger, key, prior[key])
    ledger.t0 = time.time() - prior["secs"]  # Exclude downtime; preserve cumulative active time.
    ledger.events = deepcopy(data["events"])
    ws = Workspace(data["prompt"], constraints=constraints, ledger=ledger, rounds=restored_rounds)
    for key in ("errors", "tool_history", "current_feedback", "provenance", "entities", "parse_trace",
                "judge_traces", "transitions", "atom_count"):
        setattr(ws, key, deepcopy(data.get(key, getattr(ws, key))))
    for row in ws.transitions:
        for key in ("input_image", "output_image"):
            row[key] = images.get(row.get(key), row.get(key, ""))
    from ..verifier.vector import SatisfactionVector
    from ..verifier.observation import repair_feedback
    parent_round = next(r for r in restored_rounds if r.image == parent)
    vector = SatisfactionVector.from_dicts(parent_round.verdicts)
    ws.current_feedback = {"verified": True, "image": parent, "coverage": vector.coverage_ratio(),
                           "blocking": vector.blocking_ids(), "verdicts": parent_round.verdicts,
                           "diagnosis": parent_round.diagnosis, "accepted": False,
                           "regressed": [], "newly_satisfied": [], **repair_feedback(vector)}
    ws.final_image, ws.budget = parent, budget
    ws.provenance.update(initial_source="resumed_failed_edit", resume_of=str(source),
                         resume_source_sha256=digest_file(source), resume_starting_ledger=deepcopy(prior),
                         actual_request_limit=budget - prior["exec"])
    return RuleCheckpoint(ws, source, parent, deepcopy(transition["action"]), arguments[1], receipt, prior)


def claim_checkpoint(checkpoint, outdir):
    """A source checkpoint can only fund one continuation, never parallel forks."""
    marker = checkpoint.source.with_name("resume_claim_" + checkpoint.source.stem + ".json")
    with marker.open("x", encoding="utf-8") as stream:
        json.dump({"source_sha256": digest_file(checkpoint.source), "continuation": str(outdir),
                   "starting_image_attempts": checkpoint.workspace.ledger.exec}, stream, indent=2)
    return marker
