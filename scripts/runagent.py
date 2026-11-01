import argparse
import os

from src.core.config import load as load_cfg, root
from src.core.llm import build_chat
from src.core.rundir import make_run_dir, write_meta
from src.gen.factory import build_generator
from src.data.loader import load_jsonl
from src.data.parser import Parser
from src.verifier.judge import VLMJudge
from src.agent.harness import Harness


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="config/config.yaml")
    ap.add_argument("--exp", required=True)
    ap.add_argument("--split", default="test", choices=["dev", "test"])
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--generator", default=None)
    args = ap.parse_args()

    cfg = load_cfg(args.config)
    provider = args.generator or cfg.generator.provider
    gen = build_generator(cfg, provider)
    chat = build_chat(cfg)
    judge, parser = VLMJudge(chat), Parser(chat)

    outdir = make_run_dir(root(cfg.runs.dir), args.exp)
    write_meta(outdir, cfg, args.exp, {"split": args.split, "limit": args.limit})

    harness = Harness(gen, judge, parser, chat, cfg, outdir)
    for it in load_jsonl(root(f"data/processed/{args.split}.jsonl"), args.limit):
        harness.run(it["prompt"], it["id"], atom_count=it.get("atom_count"))
    print(f"done: {os.path.relpath(outdir, root())}")


if __name__ == "__main__":
    main()
