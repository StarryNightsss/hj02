"""Explicit single-task parser inspection; importing this module never calls APIs.

--expected accepts JSON constraints for semantic comparison; type histograms alone
are never labelled semantic correctness. Running this script explicitly uses API.
"""

from pathlib import Path
import argparse
import json
from src.data.semantic import compare_semantics


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="data/processed/one.jsonl")
    ap.add_argument("--expected")
    args = ap.parse_args()
    rows = [json.loads(line) for line in Path(args.data).read_text(encoding="utf-8").splitlines() if line.strip()]
    if len(rows) != 1:
        ap.error("Select exactly one task for parser inspection")
    from src.core.config import load
    from src.core.llm import build_chat
    from src.data.parser import Parser
    actual = Parser(build_chat(load())).parse(rows[0]["prompt"])
    result = {"prompt_id": rows[0].get("id"), "constraints": [c.to_dict() for c in actual],
              "semantic_validation": "not_evaluated_without_expected_constraints"}
    if args.expected:
        expected = json.loads(Path(args.expected).read_text(encoding="utf-8"))
        result["semantic_validation"] = compare_semantics(actual, expected)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
