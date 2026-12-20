"""Parse once, persist failures too, and verify immutable taskset contents."""

from copy import deepcopy
import hashlib
import json
from pathlib import Path
import re

from ..core.errors import classify
from ..core.ledger import Ledger
from ..core.provenance import collect_provenance, digest_file, digest_json, redact
from .constraints import Constraint, Type, freeze

SCHEMA_VERSION = 1


def safe_id(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", value):
        raise ValueError("Task/experiment ID must use letters, digits, dots, underscores or hyphens")
    return value


def constraint_signature(constraints):
    rows = [c.to_dict() if isinstance(c, Constraint) else c for c in constraints]
    return digest_json(sorted(rows, key=lambda row: row["id"]))


def constraints_from_record(record):
    rows = record.get("constraints")
    if not isinstance(rows, list) or not rows:
        raise ValueError("Prepared task has no constraints")
    ids = [row.get("id") for row in rows]
    if any(not isinstance(cid, str) or not cid for cid in ids) or len(set(ids)) != len(ids):
        raise ValueError("Prepared task has missing/duplicate constraint IDs")
    for row in rows:
        Type(row.get("type"))  # Strict here; legacy result decoding is separate.
    constraints = freeze(Constraint.from_dict(row) for row in rows)
    if record.get("constraints_sha256") != constraint_signature(constraints):
        raise ValueError("Prepared task constraint signature mismatch")
    return constraints


def _write_jsonl(path, rows):
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        for row in rows:
            stream.write(json.dumps(row, ensure_ascii=False) + "\n")


def prepare_taskset(items, parser, output, *, config=None, data_path=None):
    """Never overwrite a taskset. Parse each task once at the orchestration layer."""
    items = list(items)
    ids = [safe_id(item["id"]) for item in items]
    if not items or len(set(ids)) != len(ids):
        raise ValueError("Taskset must be nonempty and have unique task IDs")
    if any(not isinstance(item.get("prompt"), str) or not item["prompt"].strip() for item in items):
        raise ValueError("Every task needs a nonempty prompt")
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    tasks, traces = [], []
    chat = getattr(parser, "chat", None)
    previous_ledger = getattr(chat, "ledger", None)
    try:
        for item in items:
            ledger = Ledger()
            if chat is not None and hasattr(chat, "ledger"):
                chat.ledger = ledger
            record = {"id": item["id"], "prompt": item["prompt"],
                      "atom_count": item.get("atom_count"), "status": "completed",
                      "constraints": [], "entities": []}
            try:
                constraints = freeze(parser.parse(item["prompt"]))
                record["constraints"] = [c.to_dict() for c in constraints]
                record["constraints_sha256"] = constraint_signature(constraints)
                constraints_from_record(record)
                record["entities"] = deepcopy(getattr(parser, "last_entities", []))
            except Exception as exc:
                record.update(status="failed", constraints=[], entities=[],
                              constraints_sha256=constraint_signature([]),
                              error=redact(classify(exc, "parse").to_dict()))
            record["prompt_sha256"] = digest_json(item["prompt"])
            tasks.append(record)
            traces.append({"id": item["id"], "status": record["status"],
                           "trace": redact(deepcopy(getattr(parser, "last_trace", {}))),
                           "ledger": ledger.summary(), "events": redact(ledger.events)})
    finally:
        if chat is not None and hasattr(chat, "ledger"):
            chat.ledger = previous_ledger
    _write_jsonl(output / "tasks.jsonl", tasks)
    _write_jsonl(output / "parse_traces.jsonl", traces)
    manifest = {"schema_version": SCHEMA_VERSION, "task_count": len(tasks),
                "completed": sum(row["status"] == "completed" for row in tasks),
                "tasks_sha256": digest_file(output / "tasks.jsonl"),
                "parse_traces_sha256": digest_file(output / "parse_traces.jsonl"),
                "parser_config": redact((config or {}).get("judge", {})),
                "provenance": collect_provenance(data_path, ids)}
    manifest["taskset_sha256"] = digest_json(manifest)
    (output / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest


def load_taskset(path):
    path = Path(path)
    manifest = json.loads((path / "manifest.json").read_text(encoding="utf-8"))
    if manifest.get("schema_version") != SCHEMA_VERSION:
        raise ValueError("Unsupported taskset schema version")
    signed = {key: value for key, value in manifest.items() if key != "taskset_sha256"}
    if manifest.get("taskset_sha256") != digest_json(signed):
        raise ValueError("Taskset manifest signature mismatch")
    for filename, key in (("tasks.jsonl", "tasks_sha256"), ("parse_traces.jsonl", "parse_traces_sha256")):
        # Manifests are computed over LF text; git autocrlf may check out CRLF.
        content = (path / filename).read_bytes().replace(b"\r\n", b"\n")
        if hashlib.sha256(content).hexdigest() != manifest.get(key):
            raise ValueError(f"Taskset file signature mismatch: {filename}")
    tasks = [json.loads(line) for line in (path / "tasks.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    ids = [safe_id(row["id"]) for row in tasks]
    if len(tasks) != manifest["task_count"] or len(set(ids)) != len(ids) or not tasks:
        raise ValueError("Invalid taskset membership")
    for row in tasks:
        if row.get("prompt_sha256") != digest_json(row.get("prompt")):
            raise ValueError("Task prompt signature mismatch")
        if row.get("status") == "completed":
            constraints_from_record(row)
        elif row.get("status") != "failed" or row.get("constraints") or not row.get("error"):
            raise ValueError("Invalid failed-task record")
    return tasks, manifest
