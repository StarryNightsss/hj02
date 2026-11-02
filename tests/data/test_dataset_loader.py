"""Functional regression tests; shared setup lives in tests.support."""

import json
from src.data.loader import load_jsonl


def test_load_jsonl_limit(tmp_path):
    p = tmp_path / "a.jsonl"
    p.write_text("\n".join(json.dumps({"id": str(i), "prompt": "p"}) for i in range(5)),
                 encoding="utf-8")
    assert len(load_jsonl(str(p))) == 5
    assert len(load_jsonl(str(p), 2)) == 2


def test_load_jsonl_skips_blank_lines(tmp_path):
    p = tmp_path / "b.jsonl"
    p.write_text('{"id": "1"}\n\n{"id": "2"}\n', encoding="utf-8")
    assert [r["id"] for r in load_jsonl(str(p))] == ["1", "2"]
