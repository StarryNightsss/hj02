"""把我们的约束解析结果和 GenEval2 官方标注逐条对比。"""

import json
import sys
from collections import Counter

from src.core.config import load as load_cfg
from src.core.llm import build_chat
from src.data.parser import Parser

SKILL_MAP = {"object": "count", "count": "count", "attribute": "attribute",
             "position": "spatial", "verb": "action"}

cfg = load_cfg()
parser = Parser(build_chat(cfg))

limit = int(sys.argv[1]) if len(sys.argv) > 1 else 5
rows = [json.loads(l) for l in open("data/raw/geneval2_data.jsonl", encoding="utf-8") if l.strip()][:limit]

print(f"{'id':10s} {'官方类型':28s} {'我们的类型':28s} 判定")
print("-" * 92)
total_official = total_ours = 0
mismatch = 0
for i, r in enumerate(rows):
    official = [SKILL_MAP.get(s, s) for s in r["skills"]]
    cs = parser.parse(r["prompt"])
    ours = [c.type.value for c in cs]
    total_official += len(official)
    total_ours += len(ours)
    oc, nc = Counter(official), Counter(ours)
    same = oc == nc
    if not same:
        mismatch += 1
    print(f"ge2_{i:04d}   {str(dict(oc)):28s} {str(dict(nc)):28s} {'OK' if same else 'DIFF'}")
    if not same:
        print(f"           {r['prompt']}")

print("-" * 92)
print(f"官方总数 {total_official} / 我们总数 {total_ours} / 类型分布不一致的 prompt: {mismatch}/{len(rows)}")
