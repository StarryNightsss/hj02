import argparse
import json
import os

from src.core.config import load as load_cfg, root
from src.core.ledger import Ledger
from src.core.llm import build_chat
from src.gen.factory import build_generator
from src.data.loader import load_jsonl
from src.data.parser import Parser
from src.verifier.judge import VLMJudge
from src.baselines.baselines import run_bestofn, run_direct


def save(outdir, traj, name):
    os.makedirs(os.path.join(outdir, "trajectories"), exist_ok=True)
    with open(os.path.join(outdir, "trajectories", name), "w", encoding="utf-8") as f:
        json.dump(traj, f, ensure_ascii=False)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="config/config.yaml")
    ap.add_argument("--exp", required=True)
    ap.add_argument("--split", default="test", choices=["dev", "test"])
    ap.add_argument("--method", default="b1", choices=["b0", "b1"])
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--generator", default=None)
    args = ap.parse_args()
    cfg = load_cfg(args.config)
    provider = args.generator or cfg.generator.provider
    gen = build_generator(cfg, provider)
    chat = build_chat(cfg)
    judge, parser = VLMJudge(chat), Parser(chat)
    outdir = root(f"{cfg.runs.dir}/{args.exp}")
    for it in load_jsonl(root(f"data/processed/{args.split}.jsonl"), args.limit):
        constraints = parser.parse(it["prompt"])
        ledger = Ledger()
        if args.method == "b0":
            img = run_direct(gen, it["prompt"], ledger)
        else:
            img = run_bestofn(gen, judge, it["prompt"], constraints, cfg.baseline.n, ledger)
        verdicts = [v.to_dict() for v in judge.verify(img, constraints)]
        ledger.add_call()
        traj = {"prompt_id": it["id"], "method": args.method, "prompt": it["prompt"],
                "constraints": [c.to_dict() for c in constraints],
                "accepted": bool(verdicts) and all(v["state"] == "satisfied" for v in verdicts),
                "final_image": img,
                "stop_reason": "accepted" if verdicts and all(
                    v["state"] == "satisfied" for v in verdicts) else args.method + "_done",
                "errors": [],
                "rounds": [{"round_no": 1, "image": img, "verdicts": verdicts,
                            "action": {"kind": args.method}, "blocking": [],
                            "diagnosis": [], "reason": ""}],
                "ledger": ledger.summary()}
        save(outdir, traj, f"{it['id']}.json")
    print(f"done: {cfg.runs.dir}/{args.exp}")


if __name__ == "__main__":
    main()
