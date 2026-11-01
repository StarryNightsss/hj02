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
from src.agent.harness import Harness
from src.baselines.baselines import run_bestofn, run_direct
from src.core.ledger import Ledger
from src.core.images import mirror

CONFIG = {"loop": "config/config.yaml", "rule": "config/config.rule.yaml"}


def baseline(cfg_path, mode, exp):
    cfg = load_cfg(cfg_path)
    gen = build_generator(cfg, cfg.generator.provider)
    chat = build_chat(cfg)
    judge, parser = VLMJudge(chat), Parser(chat)
    outdir = make_run_dir(root(cfg.runs.dir), exp)
    write_meta(outdir, cfg, exp, {"method": mode, "single": True})

    it = json.loads(open("data/processed/one.jsonl", encoding="utf-8").read())
    pid, prompt = it["id"], it["prompt"]
    ledger = Ledger()
    constraints = parser.parse(prompt)
    ledger.add_call()

    if mode == "b0":
        img = run_direct(gen, prompt, ledger)
        cands = [{"index": 1, "image": img, "verdicts": judge.verify(img, constraints)}]
        ledger.add_call()
        selected_index = 1
    else:
        img, cands = run_bestofn(gen, judge, prompt, constraints, cfg.baseline.n, ledger)
        best = max(cands, key=lambda c: (c["satisfied"], -c["index"]))
        selected_index = best["index"]

    chosen = next(c for c in cands if c["index"] == selected_index)
    final = [v.to_dict() for v in chosen["verdicts"]]
    ok = all(v["state"] == "satisfied" for v in final)

    rows = []
    for c in cands:
        picked = c["index"] == selected_index
        local = mirror(c["image"], outdir, f"{pid}_r1_c{c['index']}")
        rows.append({
            "round_no": 1, "candidate": c["index"], "image": c["image"], "local": local,
            "selected": picked,
            "satisfied": sum(1 for v in c["verdicts"] if v.state.value == "satisfied"),
            "verdicts": [v.to_dict() for v in c["verdicts"]],
            "action": {"kind": mode}, "blocking": [], "diagnosis": [], "reason": "",
        })
    local = next((r["local"] for r in rows if r["selected"]), "")
    with open(f"{outdir}/trajectories/{pid}.json", "w", encoding="utf-8") as f:
        json.dump({
            "prompt_id": pid, "method": mode, "atom_count": it.get("atom_count"),
            "prompt": prompt, "constraints": [c.to_dict() for c in constraints],
            "accepted": ok, "final_image": img, "final_local": local,
            "selected_index": selected_index,
            "stop_reason": "accepted" if ok else mode + "_done",
            "errors": [], "rounds": rows, "ledger": ledger.summary(),
        }, f, ensure_ascii=False)
    print(f"done: {outdir}")


def agent(cfg_path, exp):
    cfg = load_cfg(cfg_path)
    chat = build_chat(cfg)
    outdir = make_run_dir(root(cfg.runs.dir), exp)
    write_meta(outdir, cfg, exp, {"split": "one", "single": True})
    h = Harness(build_generator(cfg, cfg.generator.provider), VLMJudge(chat),
                Parser(chat), chat, cfg, outdir)
    it = json.loads(open("data/processed/one.jsonl", encoding="utf-8").read())
    h.run(it["prompt"], it["id"], atom_count=it.get("atom_count"))
    print(f"done: {outdir}")


def main():
    mode, exp = sys.argv[1], sys.argv[2]
    if mode in ("b0", "b1"):
        baseline("config/config.yaml", mode, exp)
    else:
        agent(CONFIG[mode], exp)


if __name__ == "__main__":
    main()
