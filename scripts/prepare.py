"""Parse one shared taskset before running any comparison method."""
import argparse

from src.core.config import load, root
from src.core.llm import build_chat
from src.data.loader import load_jsonl
from src.data.parser import Parser
from src.data.taskset import prepare_taskset, safe_id


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default="config/config.yaml")
    parser.add_argument("--taskset", required=True, help="New directory name under data/prepared")
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--data", help="JSONL containing id and prompt")
    source.add_argument("--prompt", help="Prepare one scene without generating images")
    parser.add_argument("--id", default="single", help="Task ID for --prompt")
    parser.add_argument("--split", choices=["dev", "test"], default="dev")
    parser.add_argument("--limit", type=int, default=0)
    args = parser.parse_args(argv)
    safe_id(args.taskset)
    if args.limit < 0:
        parser.error("--limit must be nonnegative")
    data_path = None if args.prompt else root(args.data or f"data/processed/{args.split}.jsonl")
    items = ([{"id": safe_id(args.id), "prompt": args.prompt}] if args.prompt
             else load_jsonl(data_path, args.limit))
    cfg = load(args.config)
    output = root("data/prepared", args.taskset)
    manifest = prepare_taskset(items, Parser(build_chat(cfg, "parser")), output, config=cfg, data_path=data_path)
    print(f"prepared: {output}; completed={manifest['completed']}/{manifest['task_count']}")


if __name__ == "__main__":
    main()
