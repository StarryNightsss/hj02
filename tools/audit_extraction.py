"""Audit parsed constraints against the dataset ground-truth vqa_list.

Compares a prepared taskset with the frozen atoms derived from the official
vqa_list: per-type over/under generation, count-number deviations, attribute
values that never appear in the ground-truth question, and parse failures.

Usage:
    python -m tools.audit_extraction --taskset data/prepared/dev_s7_audit \
        --processed data/processed/dev.jsonl
"""
import argparse
import json
from pathlib import Path
import re

from src.core.config import root
from src.data.expand import to_number

TYPES = ("count", "attribute", "spatial", "action")


def _load_jsonl(path):
    rows = {}
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if line.strip():
            row = json.loads(line)
            rows[row["id"]] = row
    return rows


def _load_raw(path):
    rows = {}
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if line.strip():
            row = json.loads(line)
            rows[row.get("prompt")] = row
    return rows


def _norm_word(word):
    word = (word or "").strip().lower()
    if word.endswith("ies") and len(word) > 4:
        return word[:-3] + "y"
    if word.endswith("es") and len(word) > 3 and word[-2] in "sxz":
        return word[:-2]
    if word.endswith("s") and len(word) > 3:
        return word[:-1]
    return word


def audit(taskset, processed, raw_path):
    tasks = _load_jsonl(Path(taskset) / "tasks.jsonl")
    ground = _load_jsonl(processed)
    raw = _load_raw(raw_path)
    stats = {t: {"gt": 0, "parsed": 0, "over_tasks": 0, "under_tasks": 0} for t in TYPES}
    over, under, count_dev, attr_missing, parse_fail = [], [], [], [], []

    for tid, task in tasks.items():
        if task.get("status") != "completed":
            parse_fail.append({"id": tid, "error": task.get("error")})
            continue
        atoms = ground.get(tid, {}).get("atoms", [])
        cs = task.get("constraints", [])
        for t in TYPES:
            gtn = sum(1 for a in atoms if a["type"] == t)
            pn = sum(1 for c in cs if c["type"] == t)
            stats[t]["gt"] += gtn
            stats[t]["parsed"] += pn
            if pn > gtn:
                stats[t]["over_tasks"] += 1
                over.append({"id": tid, "type": t, "gt": gtn, "parsed": pn})
            elif pn < gtn:
                stats[t]["under_tasks"] += 1
                under.append({"id": tid, "type": t, "gt": gtn, "parsed": pn})

        answers = {}
        for item in raw.get(task.get("prompt"), {}).get("vqa_list") or []:
            q, a = item[0], item[1]
            match = re.match(r"How many (.+?) (?:are|is) in the image", q)
            if match:
                answers[_norm_word(match.group(1))] = to_number(a)
        for c in cs:
            if c.get("type") == "count" and c.get("params", {}).get("mode") == "exact":
                key = _norm_word(c.get("subject"))
                if key in answers and answers[key] != int(c["params"].get("n", -1)):
                    count_dev.append({"id": tid, "subject": key, "expected": answers[key],
                                      "parsed_n": c["params"].get("n")})

        gt_attr_text = [a["text"].lower() for a in atoms if a["type"] == "attribute"]
        for c in cs:
            if c.get("type") == "attribute" and gt_attr_text:
                value = str(c.get("params", {}).get("value") or "").lower()
                if value and not any(value in text for text in gt_attr_text):
                    attr_missing.append({"id": tid, "value": value, "gt": gt_attr_text})

    aligned = not (parse_fail or over or under or count_dev or attr_missing)
    return {"tasks": len(tasks), "aligned": aligned, "stats": stats, "over": over, "under": under,
            "count_deviations": count_dev, "attribute_values_missing": attr_missing,
            "parse_failures": parse_fail}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--taskset", required=True, help="Prepared taskset directory")
    parser.add_argument("--processed", default="data/processed/dev.jsonl",
                        help="Processed split with ground-truth atoms (dev.jsonl / test.jsonl)")
    parser.add_argument("--raw", default="data/raw/geneval2_data.jsonl")
    parser.add_argument("--json", default="", help="Optional JSON report path")
    args = parser.parse_args()
    result = audit(root(args.taskset), root(args.processed), root(args.raw))
    print("tasks=%d aligned=%s" % (result["tasks"], result["aligned"]))
    for t in TYPES:
        s = result["stats"][t]
        print("  %-9s gt=%3d parsed=%3d over=%2d under=%2d" % (
            t, s["gt"], s["parsed"], s["over_tasks"], s["under_tasks"]))
    for key, label in (("parse_failures", "parse failures"), ("over", "over-generation"),
                       ("under", "under-generation"), ("count_deviations", "count deviations"),
                       ("attribute_values_missing", "attribute values missing from GT")):
        if result[key]:
            print("%s: %s" % (label, json.dumps(result[key], ensure_ascii=False)[:800]))
    if args.json:
        Path(args.json).write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0 if result["aligned"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
