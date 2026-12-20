"""All four methods consume the same prepared task and persistence protocol."""

from copy import deepcopy
import dataclasses

from .agent.harness import Harness
from .baselines.baselines import run_bestofn, run_direct
from .core.config import Cfg, root, validate
from .core.errors import classify
from .core.ledger import Ledger
from .core.llm import build_chat
from .core.provenance import load_initial_trajectory
from .core.rundir import make_run_dir, save_trajectory, write_meta
from .data.taskset import constraints_from_record, constraint_signature, load_taskset, safe_id
from .eval.comparison import experiment_protocol
from .gen.factory import build_generator
from .runstate import Round, Workspace
from .verifier.acceptance import final_selection
from .verifier.judge import VLMJudge
from .verifier.quality import QualityReviewer
from .verifier.service import VerificationService


def run_task(item, method, cfg, gen, judge, chat, outdir, protocol, *, initial_image=""):
    ledger = Ledger()
    if chat is not None and hasattr(chat, "ledger"):
        chat.ledger = ledger
    judge_chat = getattr(judge, "chat", None)
    if judge_chat is not None and hasattr(judge_chat, "ledger"):
        judge_chat.ledger = ledger
    constraints = constraints_from_record(item) if item["status"] == "completed" else ()
    metadata = {"taskset_sha256": protocol["common"]["taskset_sha256"],
                "experiment_protocol": protocol, "constraints_sha256": item["constraints_sha256"]}
    if item["status"] == "completed" and method in {"rule", "loop"}:
        harness = Harness(gen, judge, None, chat, cfg, outdir, ledger=ledger)
        return harness.run(item["prompt"], item["id"], method, item.get("atom_count"),
                           initial_image=initial_image, initial_constraints=constraints,
                           task_metadata=metadata, prepared_task=item)

    ws = Workspace(item["prompt"], constraints=constraints, ledger=ledger)
    ws.atom_count = item.get("atom_count")
    ws.entities = item.get("entities", [])
    ws.provenance = {"initial_source": "generated", **metadata}
    ws.parse_trace = {"status": "prepared", "task_status": item["status"]}
    ws.budget = protocol["image_budget"]
    if hasattr(judge, "traces"):
        judge.traces = []
    if item["status"] == "failed":
        ws.stop_reason = "parse_failed"
        ws.errors.append(str(item["error"]))
    else:
        qcfg = cfg.agent.get("quality", {})
        quality = QualityReviewer(chat, ledger, qcfg.get("enabled", False), qcfg.get("max_calls", 0))
        try:
            if method == "b0":
                image = run_direct(gen, ws.prompt, ledger)
                ws.final_image = image
                verdicts = VerificationService(judge, ledger).verify(image, constraints)
                ws.rounds.append(Round(0, image, [v.to_dict() for v in verdicts],
                                       {"kind": "b0"}, quality=quality.review(image)))
            else:
                image, candidates = run_bestofn(gen, judge, ws.prompt, constraints, ws.budget, ledger, quality,
                    stop_on_success=cfg.baseline.get("stop_on_success", False))
                ws.final_image = image
                ws.rounds = [Round(index, c["image"], [v.to_dict() for v in c["verdicts"]],
                                   {"kind": "candidate"}, quality=c["quality"])
                             for index, c in enumerate(candidates)]
            ws.stop_reason = method + "_done"
        except Exception as exc:
            ws.errors.append(str(classify(exc, method)))
            ws.stop_reason = "error"
    rows = [dict(dataclasses.asdict(row), round_id=f"round_{index}") for index, row in enumerate(ws.rounds)]
    selection = final_selection(constraints, rows, ws.final_image)
    ws.accepted = selection["accepted"]
    for key in ("selected_round_id", "final_verdicts", "final_validation"):
        setattr(ws, key, selection[key])
    if ws.accepted:
        ws.stop_reason = "accepted"
    ws.final_quality = next((row.quality for row in ws.rounds if row.image == ws.final_image), {"status": "not_evaluated"})
    ws.judge_traces = deepcopy(getattr(judge, "traces", []))
    save_trajectory(outdir, {"prompt_id": item["id"], "method": method, "atom_count": ws.atom_count,
                            **ws.snapshot(), "rounds": rows, **selection}, ledger)
    return ws


def run_experiment(cfg, taskset, method, experiment, *, limit=0, task_id=None, generator=None,
                   initial_image="", initial_trajectory="", backends=None):
    """Backend injection supports offline integration tests without mock CLI modes."""
    cfg = Cfg(deepcopy(dict(cfg)))
    validate(cfg, method)
    safe_id(experiment)
    if type(limit) is not int or limit < 0:
        raise ValueError("limit must be nonnegative")
    items, manifest = load_taskset(taskset)
    if task_id:
        items = [item for item in items if item["id"] == task_id]
    if limit:
        items = items[:limit]
    if not items:
        raise ValueError("No selected tasks")
    if initial_image and initial_trajectory:
        raise ValueError("Choose one initial image source")
    if initial_image or initial_trajectory:
        if len(items) != 1 or method not in {"rule", "loop"} or items[0]["status"] != "completed":
            raise ValueError("Initial-image reuse requires one successfully prepared agent task")
    if initial_trajectory:
        initial_image, old_constraints = load_initial_trajectory(initial_trajectory, items[0]["prompt"])
        if constraint_signature(old_constraints) != items[0]["constraints_sha256"]:
            raise ValueError("Initial trajectory constraints differ from the prepared task")
    if generator:
        cfg["generator"]["provider"] = generator
    cfg["agent"]["mode"] = method if method in {"rule", "loop"} else "loop"
    protocol = experiment_protocol(cfg, manifest["taskset_sha256"], method)
    if backends is None:
        chat = build_chat(cfg, "director")
        gen, judge = build_generator(cfg, cfg.generator.provider), VLMJudge(build_chat(cfg), format_repair_retries=cfg.judge.get("format_repair_retries", 0))
    else:
        gen, judge, chat = backends
    outdir = make_run_dir(root(cfg.runs.dir), experiment)
    write_meta(outdir, cfg, experiment, {"method": method, "experiment_protocol": protocol,
               "taskset_manifest": manifest, "selected_task_ids": [item["id"] for item in items],
               "initial_trajectory": initial_trajectory},
               data_path=str(taskset) + "/tasks.jsonl", prompt_ids=[item["id"] for item in items])
    for item in items:
        run_task(item, method, cfg, gen, judge, chat, outdir, protocol, initial_image=initial_image)
    return outdir
