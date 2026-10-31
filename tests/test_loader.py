import json
import os

from src.data.loader import load_jsonl, normalize


def test_load_jsonl_limit(tmp_path):
    p = tmp_path / "a.jsonl"
    p.write_text("\n".join(json.dumps({"id": str(i), "prompt": "p"}) for i in range(5)), encoding="utf-8")
    assert len(load_jsonl(str(p))) == 5
    assert len(load_jsonl(str(p), 2)) == 2


def test_normalize_defaults():
    r = normalize({"id": 7, "prompt": "p"})
    assert r["id"] == "7"
    assert r["atoms"] == []
