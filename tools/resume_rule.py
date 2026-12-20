"""Resume a rule task at a saved failed edit, without regenerating its initial image."""
import argparse
from copy import deepcopy
import json
from pathlib import Path

from src.agent.harness import Harness
from src.agent.recovery import claim_checkpoint, load_rule_checkpoint
from src.agent.instructions import source_verdict
from src.core.config import load, root, validate
from src.core.llm import build_chat
from src.core.provenance import digest_file
from src.core.rundir import make_run_dir, write_meta
from src.data.taskset import safe_id
from src.editing.local_editor import LocalEditor
from src.eval.comparison import experiment_protocol
from src.gen.factory import build_generator
from src.verifier.judge import VLMJudge


DEFAULT = "outputs/runs/20261220-203117_rule_s1337177162_ten_ge2_0671/trajectories/ge2_0671.json"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--trajectory", default=DEFAULT)
    ap.add_argument("--config", default="config/config.yaml")
    ap.add_argument("--exp", default="rule_resume_s1337177162_ge2_0671")
    ap.add_argument("--dry-run", action="store_true", help="Validate local recovery data without API calls")
    args = ap.parse_args(argv)
    safe_id(args.exp)
    checkpoint = load_rule_checkpoint(root(args.trajectory))
    cfg = load(args.config)
    cfg["agent"]["mode"] = "rule"
    validate(cfg, "rule")
    original = json.loads((checkpoint.source.parent.parent / "meta.json").read_text(encoding="utf-8"))
    for key in ("generator", "judge", "agent"):
        if dict(cfg[key]) != original["effective_config"][key]:
            ap.error("Recovery settings differ from source: " + key)
    ws = checkpoint.workspace
    if checkpoint.receipt:
        parent = next(r for r in ws.rounds if r.image == checkpoint.parent)
        target = next(c for c in ws.constraints if c.id == checkpoint.action["constraint_id"])
        LocalEditor(None, "", cfg.agent.local_edit).resume_edit(checkpoint.receipt, target, parent,
            source_verdict(ws.rounds, checkpoint.parent, target.id), validate_only=True)
    print(f"Resume {checkpoint.source.stem}: used {ws.ledger.exec}/{ws.budget} image attempts; "
          f"pending {'local' if checkpoint.receipt else 'whole'} edit", flush=True)
    if args.dry_run:
        print("Recovery validation passed; API calls: 0")
        return 0
    marker = checkpoint.source.with_name("resume_claim_" + checkpoint.source.stem + ".json")
    if marker.exists():
        ap.error("Source was already resumed; use the latest continuation checkpoint")
    chat = build_chat(cfg, "director")
    judge = VLMJudge(build_chat(cfg), format_repair_retries=cfg.judge.get("format_repair_retries", 0))
    generator = build_generator(cfg, cfg.generator.provider)
    outdir = make_run_dir(root(cfg.runs.dir), args.exp)
    claim_checkpoint(checkpoint, outdir)
    protocol = experiment_protocol(cfg, ws.provenance["taskset_sha256"], "rule")
    metadata = {"experiment_protocol": protocol, "resume_of": str(checkpoint.source),
                "resume_source_sha256": digest_file(checkpoint.source)}
    write_meta(outdir, cfg, args.exp, {"method": "rule", "experiment_protocol": protocol,
               "selected_task_ids": [checkpoint.source.stem], "resume_of": str(checkpoint.source)},
               data_path=str(checkpoint.source), prompt_ids=[checkpoint.source.stem])
    before = deepcopy(checkpoint.source_ledger)
    result = Harness(generator, judge, None, chat, cfg, outdir).resume_rule(checkpoint, metadata)
    after = result.ledger.summary()
    report = {"source": str(checkpoint.source), "run": outdir, "accepted": result.accepted,
              "stop_reason": result.stop_reason, "starting_ledger": before, "cumulative_ledger": after,
              "new_usage": {k: round(after[k] - before[k], 2) for k in
                            ("exec", "calls", "in_tokens", "out_tokens", "secs")}}
    (Path(outdir) / "resume.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Resume finished: accepted={result.accepted}, stop={result.stop_reason}; "
          f"new image calls={report['new_usage']['exec']}, cumulative={after['exec']}/{ws.budget}")
    print(f"Result: {outdir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
