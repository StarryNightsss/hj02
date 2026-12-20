import json
import pytest

from src.eval.loader import load_trajectories


def test_loader_preserves_legacy_evidence_and_missing_protocol(tmp_path):
    directory = tmp_path / "trajectories"
    directory.mkdir()
    original = {"prompt_id": "old", "rounds": [{"image": "a", "verdicts": []}]}
    (directory / "old.json").write_text(json.dumps(original), encoding="utf-8")
    row = load_trajectories(tmp_path)[0]
    assert row["result_format"] == "legacy" and row["rounds"] == original["rounds"]
    assert not row["provenance"].get("experiment_protocol")


def test_invalid_result_is_not_silently_dropped(tmp_path):
    (tmp_path / "trajectories").mkdir()
    (tmp_path / "trajectories/bad.json").write_text("[]", encoding="utf-8")
    with pytest.raises(ValueError):
        load_trajectories(tmp_path)
