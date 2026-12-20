import json

from tools.audit_extraction import audit


def _write(path, rows):
    path.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")


def _fixture(tmp_path):
    tasks = tmp_path / "tasks"
    tasks.mkdir()
    _write(tasks / "tasks.jsonl", [{
        "id": "t1", "prompt": "two red cats", "status": "completed",
        "constraints": [
            {"type": "count", "subject": "cat", "params": {"mode": "exact", "n": 2}},
            {"type": "attribute", "subject": "cat", "params": {"attr": "color", "value": "red"}},
        ],
    }])
    _write(tmp_path / "processed.jsonl", [{
        "id": "t1", "prompt": "two red cats",
        "atoms": [{"type": "count", "text": "How many cats are in the image?"},
                  {"type": "attribute", "text": "Are the cats red?"}],
    }])
    _write(tmp_path / "raw.jsonl", [{
        "prompt": "two red cats",
        "vqa_list": [["How many cats are in the image?", "two"], ["Are the cats red?", "Yes"]],
    }])
    return tasks


def test_audit_reports_aligned_taskset(tmp_path):
    tasks = _fixture(tmp_path)
    result = audit(tasks, tmp_path / "processed.jsonl", tmp_path / "raw.jsonl")
    assert result["aligned"] is True
    assert result["stats"]["count"]["gt"] == result["stats"]["count"]["parsed"] == 1


def test_audit_flags_parse_failure(tmp_path):
    tasks = _fixture(tmp_path)
    _write(tasks / "tasks.jsonl", [{
        "id": "t1", "prompt": "two red cats", "status": "failed", "error": {"code": "boom"},
        "constraints": [],
    }])
    result = audit(tasks, tmp_path / "processed.jsonl", tmp_path / "raw.jsonl")
    assert result["aligned"] is False
    assert result["parse_failures"][0]["id"] == "t1"


def test_audit_flags_under_generation(tmp_path):
    tasks = _fixture(tmp_path)
    _write(tasks / "tasks.jsonl", [{
        "id": "t1", "prompt": "two red cats", "status": "completed",
        "constraints": [{"type": "count", "subject": "cat", "params": {"mode": "exact", "n": 2}}],
    }])
    result = audit(tasks, tmp_path / "processed.jsonl", tmp_path / "raw.jsonl")
    assert result["aligned"] is False
    assert result["stats"]["attribute"]["under_tasks"] == 1
