"""对单条 prompt 跑四条管线之一，用于验证修复效果。

用法: python -m tools.oneprompt <mode> <exp>
  mode: b0 | b1 | loop | rule
"""

import json
import sys

from src.core.config import load as load_cfg, root
from src.core.llm import build_chat
from src.core.rundir import make_run_dir, write_meta
from src.gen.factory import build_generator
from src.data.parser import Parser
from src.verifier.judge import VLMJudge
from src.verifier.acceptance import final_selection
from src.agent.harness import Harness
from src.baselines.baselines import run_bestofn, run_direct
from src.verifier.quality import QualityReviewer
from src.core.ledger import Ledger
from src.core.images import mirror

CONFIG = {"loop": "config/config.yaml", "rule": "config/config.rule.yaml"}


def baseline(cfg_path, mode, exp):
    cfg = load_cfg(cfg_path)
    gen = build_generator(cfg, cfg.generator.provider)
    chat = build_chat(cfg)
    judge, parser = VLMJudge(chat), Parser(chat)
    outdir = make_run_dir(root(cfg.runs.dir), exp)
    it = json.loads(open("data/processed/one.jsonl", encoding="utf-8").read())
    write_meta(outdir, cfg, exp, {"method": mode, "single": True},
               data_path="data/processed/one.jsonl", prompt_ids=[it["id"]])
    pid, prompt = it["id"], it["prompt"]
    ledger = Ledger()
    chat.ledger = ledger
    qcfg = cfg.get("agent", {}).get("quality", {})
    quality = QualityReviewer(chat, ledger, qcfg.get("enabled", False), qcfg.get("max_calls", 0))
    constraints = parser.parse(prompt)

    if mode == "b0":
        img = run_direct(gen, prompt, ledger)
        cands = [{"index": 1, "image": img, "verdicts": judge.verify(img, constraints), "quality": quality.review(img)}]
        selected_index = 1
    else:
        img, cands = run_bestofn(gen, judge, prompt, constraints, cfg.baseline.n, ledger, quality)
        best = next(c for c in cands if c["image"] == img)
        selected_index = best["index"]


    rows = []
    for c in cands:
        picked = c["index"] == selected_index
        local = mirror(c["image"], outdir, f"{pid}_r1_c{c['index']}")
        rows.append({
            "round_no": 1, "candidate": c["index"], "image": c["image"], "local": local,
            "selected": picked, "quality": c.get("quality", {"status": "not_evaluated"}),
            "satisfied": sum(1 for v in c["verdicts"] if v.state.value == "satisfied"),
            "verdicts": [v.to_dict() for v in c["verdicts"]],
            "action": {"kind": mode}, "blocking": [], "diagnosis": [], "reason": "",
        })
    local = next((r["local"] for r in rows if r["selected"]), "")
    for index, row in enumerate(rows):
        row["round_id"] = f"round_{index}"
    selection = final_selection(constraints, rows, img)
    ok = selection["accepted"]
    with open(f"{outdir}/trajectories/{pid}.json", "w", encoding="utf-8") as f:
        json.dump({
            "prompt_id": pid, "method": mode, "atom_count": it.get("atom_count"),
            "prompt": prompt, "constraints": [c.to_dict() for c in constraints],
            "accepted": ok, "final_image": img, "final_local": local,
            "selected_index": selected_index,
            "stop_reason": "accepted" if ok else mode + "_done",
            "errors": [], "rounds": rows, "ledger": ledger.summary(),
            "events": ledger.events, **selection,
        }, f, ensure_ascii=False)
    print(f"done: {outdir}")


def agent(cfg_path, exp, initial_trajectory="", parse_only=False):
    cfg = load_cfg(cfg_path)
    chat = build_chat(cfg)
    outdir = make_run_dir(root(cfg.runs.dir), exp)
    it = json.loads(open("data/processed/one.jsonl", encoding="utf-8").read())
    write_meta(outdir, cfg, exp, {"split": "one", "single": True, "initial_trajectory": initial_trajectory,
                                "parse_only": parse_only},
               data_path="data/processed/one.jsonl", prompt_ids=[it["id"]])
    if parse_only:
        from pathlib import Path
        from src.agent.runstate import Workspace
        from src.agent.modules.parse import freeze
        parser = Parser(chat)
        ws = Workspace(it["prompt"])
        chat.ledger = ws.ledger
        try:
            ws.constraints = freeze(parser.parse(it["prompt"]))
            ws.entities = parser.last_entities
            ws.stop_reason = "parse_only_completed"
        except Exception as exc:
            ws.stop_reason = "parse_failed"
            ws.errors.append(str(exc))
        ws.parse_trace = parser.last_trace
        target = Path(outdir) / "trajectories" / f"{it['id']}.json"
        target.write_text(json.dumps({**ws.snapshot(), "prompt_id": it["id"], "parse_only": True},
                                     ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"{ws.stop_reason}: {outdir}")
        return
    h = Harness(build_generator(cfg, cfg.generator.provider), VLMJudge(chat),
                Parser(chat), chat, cfg, outdir)
    image, constraints = "", None
    if initial_trajectory:
        from src.core.provenance import load_initial_trajectory
        image, constraints = load_initial_trajectory(initial_trajectory, it["prompt"])
    h.run(it["prompt"], it["id"], atom_count=it.get("atom_count"),
          initial_image=image, initial_constraints=constraints)
    print(f"done: {outdir}")


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["loop", "rule", "b0", "b1"])
    ap.add_argument("exp")
    ap.add_argument("--initial-trajectory", default="")
    ap.add_argument("--parse-only", action="store_true", help="Diagnose one parser run without image calls")
    args = ap.parse_args()
    if args.parse_only and (args.mode not in ("loop", "rule") or args.initial_trajectory):
        ap.error("--parse-only requires an agent mode and fresh parsing")
    if args.mode in ("b0", "b1"):
        if args.initial_trajectory:
            ap.error("Initial-image reuse is a repair-only agent experiment")
        baseline("config/config.yaml", args.mode, args.exp)
    else:
        agent(CONFIG[args.mode], args.exp, args.initial_trajectory, args.parse_only)


if __name__ == "__main__":
    main()
