import json
import pytest

from src.data.taskset import prepare_taskset, load_taskset, constraints_from_record
from tests.fakes import FakeParser
from tests.support import one_count_constraint_list


def test_taskset_roundtrip_is_deeply_frozen_and_never_reparsed(tmp_path):
    parser = FakeParser(one_count_constraint_list())
    manifest = prepare_taskset([{"id": "a", "prompt": "one cat"}], parser, tmp_path / "set")
    rows, loaded = load_taskset(tmp_path / "set")
    assert loaded == manifest
    constraints = constraints_from_record(rows[0])
    with pytest.raises(TypeError):
        constraints[0].params["n"] = 100
    with pytest.raises(FileExistsError):
        prepare_taskset([{"id": "a", "prompt": "changed"}], parser, tmp_path / "set")


@pytest.mark.parametrize("filename", ["tasks.jsonl", "parse_traces.jsonl", "manifest.json"])
def test_taskset_tampering_is_rejected(tmp_path, filename):
    directory = tmp_path / "set"
    prepare_taskset([{"id": "a", "prompt": "p"}], FakeParser(one_count_constraint_list()), directory)
    path = directory / filename
    if filename == "manifest.json":
        data = json.loads(path.read_text(encoding="utf-8"))
        data["task_count"] = 999
        path.write_text(json.dumps(data), encoding="utf-8")
    else:
        path.write_text(path.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="signature mismatch"):
        load_taskset(directory)


def test_taskset_accepts_git_autocrlf_checkout(tmp_path):
    directory = tmp_path / "set"
    prepare_taskset([{"id": "a", "prompt": "p"}], FakeParser(one_count_constraint_list()), directory)
    for name in ("tasks.jsonl", "parse_traces.jsonl"):
        path = directory / name
        path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))
    rows, _ = load_taskset(directory)
    assert rows[0]["id"] == "a"


def test_parse_failures_remain_in_taskset_denominator(tmp_path):
    class Parser:
        def parse(self, prompt):
            if prompt == "bad":
                raise ValueError("invalid binding")
            return one_count_constraint_list()
    manifest = prepare_taskset([{"id": "a", "prompt": "bad"}, {"id": "b", "prompt": "ok"}], Parser(), tmp_path / "set")
    rows, _ = load_taskset(tmp_path / "set")
    assert manifest["task_count"] == 2 and manifest["completed"] == 1
    assert rows[0]["status"] == "failed" and not rows[0]["constraints"]


@pytest.mark.parametrize("items", [[{"id": "../escape", "prompt": "p"}],
                                  [{"id": "a", "prompt": "p"}, {"id": "a", "prompt": "q"}]])
def test_invalid_task_ids_rejected_before_creating_directory(tmp_path, items):
    with pytest.raises(ValueError):
        prepare_taskset(items, FakeParser([]), tmp_path / "set")
    assert not (tmp_path / "set").exists()
