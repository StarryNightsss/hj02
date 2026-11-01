"""单条验证：检查一条轨迹是否符合预期。"""

import glob
import json
import os
import sys

run = sys.argv[1]
dirs = sorted(glob.glob("outputs/runs/*" + run))
if not dirs:
    raise SystemExit("no run dir for " + run)
d = dirs[-1]
files = sorted(glob.glob(d + "/trajectories/*.json"))
imgs = os.listdir(d + "/images") if os.path.isdir(d + "/images") else []
meta = json.load(open(d + "/meta.json", encoding="utf-8"))
t = json.load(open(files[0], encoding="utf-8"))

print(f"run      : {os.path.basename(d)}")
print(f"meta     : generator={meta.get('generator')} mode={meta.get('mode')} "
      f"budget={meta.get('budget')} method={meta.get('method')}")
print(f"prompt   : {t['prompt_id']} | atom_count={t.get('atom_count')}")
print(f"stop     : {t['stop_reason']} | accepted={t['accepted']}")
print(f"ledger   : exec={t['ledger']['exec']} calls={t['ledger']['calls']} "
      f"tok={(t['ledger']['in_tokens'] or 0) + (t['ledger']['out_tokens'] or 0)} "
      f"secs={t['ledger']['secs']}")
print(f"约束     : {len(t['constraints'])} 条  ({[c['type'] for c in t['constraints']]})")
print(f"rounds   : {len(t['rounds'])}")
for r in t["rounds"]:
    sat = sum(1 for v in r["verdicts"] if v["state"] == "satisfied")
    kind = r["action"].get("kind")
    cand = r.get("candidate", "")
    sel = " ★" if r.get("selected") else ""
    print(f"   r{r['round_no']} {kind:16s} c{cand}  {sat}/{len(r['verdicts'])}{sel}")
print(f"图片     : {len(imgs)} 张   {imgs[:4]}")
print(f"final    : {t.get('final_local', '')!r}")
print(f"errors   : {t['errors'] or '无'}")
