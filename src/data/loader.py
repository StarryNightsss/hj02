import json
import os
import random


def load_jsonl(path, limit=0):
    items = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                items.append(json.loads(line))
    return items[:limit] if limit else items


def load_hf(repo, split="train"):
    try:
        from datasets import load_dataset
    except ImportError:
        raise SystemExit("未安装 datasets；pip install datasets 或改用 local 数据源")
    return [normalize(r) for r in load_dataset(repo, split=split)]


def normalize(row):
    return {"id": str(row["id"]),
            "prompt": row["prompt"],
            "atoms": list(row.get("atoms") or []),
            "atom_count": row.get("atom_count")}


def sample_split(items, dev_size, test_size, seed):
    rng = random.Random(seed)
    shuffled = items[:]
    rng.shuffle(shuffled)
    return shuffled[:dev_size], shuffled[dev_size:dev_size + test_size]


def prepare(cfg):
    if cfg.data.source == "hf":
        items = load_hf(cfg.data.hf_repo, cfg.data.hf_split)
    else:
        items = [normalize(r) for r in load_jsonl(cfg.data.local_path)]
    return sample_split(items, cfg.data.dev_size, cfg.data.test_size, cfg.data.seed)
