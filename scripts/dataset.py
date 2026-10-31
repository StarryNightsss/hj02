import argparse
import json
import os
import random

from src.core.config import load as load_cfg, root

SRC = "data/raw/geneval2_data.jsonl"
DST = "data/raw/gen_eval2.jsonl"

SKILL_MAP = {
    "object": "count",
    "count": "count",
    "attribute": "attribute",
    "position": "spatial",
    "verb": "action",
}


def convert(rows):
    out = []
    for i, r in enumerate(rows):
        atoms, seen = [], set()
        for skill, vqa in zip(r.get("skills") or [], r.get("vqa_list") or []):
            q = vqa[0] if isinstance(vqa, (list, tuple)) and vqa else str(vqa)
            t = SKILL_MAP.get(skill)
            if not t or not q or (t, q) in seen:
                continue
            seen.add((t, q))
            atoms.append({"type": t, "text": q})
        out.append({"id": "ge2_%04d" % i, "prompt": r["prompt"],
                    "atoms": atoms, "atom_count": r.get("atom_count")})
    return out


def dump(path, items):
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        for it in items:
            f.write(json.dumps(it, ensure_ascii=False) + "\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="config/config.yaml")
    args = ap.parse_args()
    cfg = load_cfg(args.config)

    src = root(SRC)
    if not os.path.exists(src):
        raise SystemExit(f"缺少 {SRC}，先下载官方 GenEval2 数据")
    with open(src, encoding="utf-8") as f:
        rows = [json.loads(line) for line in f if line.strip()]

    items = convert(rows)
    dump(root(DST), items)

    dev_size, test_size, seed = cfg.data.dev_size, cfg.data.test_size, cfg.data.seed
    if len(items) < dev_size + test_size:
        raise SystemExit(f"数据不足：需要 {dev_size + test_size} 条，实际 {len(items)} 条")
    rng = random.Random(seed)
    rng.shuffle(items)
    dev = items[:dev_size]
    test = items[dev_size:dev_size + test_size]

    os.makedirs(root("data/processed"), exist_ok=True)
    dump(root("data/processed/dev.jsonl"), dev)
    dump(root("data/processed/test.jsonl"), test)
    print(f"converted {len(items)} -> {DST}")
    print(f"dev={len(dev)} test={len(test)}")


if __name__ == "__main__":
    main()
