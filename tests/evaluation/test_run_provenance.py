"""Functional regression tests; shared setup lives in tests.support."""

import json
import pytest
from src.agent.harness import Harness
from src.core.config import Cfg
from src.core.provenance import collect_provenance, digest_json, load_initial_trajectory
from src.core.rundir import write_meta
from src.data.constraints import Constraint, Type
from src.eval.report import build_report
from tests.fakes import FakeGenerator, FakeJudge
from tests.support import _round, _traj, make_cfg, single_task


def test_report_separates_reused_initial_image_protocol(tmp_path):
    a, b = single_task(), single_task()
    b["provenance"] = {"initial_source": "reused"}
    rows = build_report({"a": [a], "b": [b]}, str(tmp_path))
    assert "dP" not in rows[1]


def test_provenance_hashes_data_skills_and_selected_ids(tmp_path):
    data = tmp_path / "data.jsonl"
    data.write_text("one", encoding="utf-8")
    before = collect_provenance(data, ["x"])
    data.write_text("two", encoding="utf-8")
    after = collect_provenance(data, ["x"])
    assert before["data_sha256"] != after["data_sha256"]
    assert before["skills_sha256"] == after["skills_sha256"]
    assert before["prompt_ids"] == ["x"] and before["source_sha256"]


def test_meta_records_actual_qwen_model_and_redacts_secrets(tmp_path):
    cfg = Cfg({"generator": {"provider": "qwenimage", "model": "unused", "qwen_model": "actual", "api_key": "SECRET"},
               "judge": {"model": "judge", "endpoint": "https://user:SECRET@example.com/api?token=SECRET"},
               "agent": {"mode": "loop"}})
    meta = write_meta(str(tmp_path), cfg, "offline", {"cli": {"api_key": "SECRET"}})
    assert meta["generator_model"] == "actual"
    assert "SECRET" not in json.dumps(meta)
    assert meta["effective_config"]["generator"]["api_key"] == "[REDACTED]"


def test_initial_trajectory_reuses_frozen_constraints_and_rejects_other_prompt(tmp_path):
    t = single_task()
    path = tmp_path / "initial.json"
    path.write_text(json.dumps(t), encoding="utf-8")
    image, constraints = load_initial_trajectory(path, "p")
    assert image == "a" and constraints[0].id == "c1"
    with pytest.raises(ValueError, match="different prompt"):
        load_initial_trajectory(path, "another")


def test_reused_initial_does_not_generate_or_parse_and_reserves_comparison_slot(tmp_path):
    class MustNotParse:
        def parse(self, prompt):
            raise AssertionError("unexpected parser call")
    gen = FakeGenerator()
    c = Constraint("c1", Type.COUNT, "one box", "box", {"mode": "exact", "n": 1})
    ws = Harness(gen, FakeJudge(ok_every=1), MustNotParse(), None,
                 make_cfg(budget=1), str(tmp_path)).run("p", "reuse", initial_image="fake://img_1", initial_constraints=[c])
    assert ws.accepted and gen.n == 0 and ws.ledger.exec == 0
    assert ws.provenance["actual_request_limit"] == 0 and ws.provenance["initial_source"] == "reused"
    assert ws.provenance["constraints_sha256"] == digest_json([c.to_dict()])


def test_initial_trajectory_uses_first_image_not_final_best(tmp_path):
    t = _traj([_round(0, "initial", False), _round(1, "final", True)], "final")
    path = tmp_path / "trajectory.json"
    path.write_text(json.dumps(t), encoding="utf-8")
    assert load_initial_trajectory(path, "p")[0] == "initial"


def test_local_initial_image_round_trip_without_network(tmp_path):
    from src.core.images import as_image_ref, save
    path = tmp_path / "test.png"
    payload = b"\x89PNG\r\n\x1a\nsynthetic fixture"
    path.write_bytes(payload)
    ref = as_image_ref(str(path))
    assert ref.startswith("data:image/png;base64,")
    saved = save(ref, str(tmp_path / "copy"), "image")
    from pathlib import Path
    assert Path(saved).read_bytes() == payload


def test_initial_trajectory_prefers_saved_artifact(tmp_path):
    run = tmp_path / "run"
    (run / "trajectories").mkdir(parents=True)
    (run / "images").mkdir()
    image = run / "images/initial.png"
    image.write_bytes(b"fixture")
    t = single_task()
    t["rounds"][0]["local"] = "images/initial.png"
    path = run / "trajectories/p.json"
    path.write_text(json.dumps(t), encoding="utf-8")
    assert load_initial_trajectory(path, "p")[0] == str(image)


def test_nonsecret_config_token_limit_is_preserved():
    from src.core.provenance import redact
    assert redact({"max_tokens": 1000, "access_token": "secret"}) == {"max_tokens": 1000, "access_token": "[REDACTED]"}


def test_runagent_cli_records_actual_override_and_exact_selected_ids(tmp_path, monkeypatch):
    import sys
    from scripts import runagent
    data = tmp_path / "one.jsonl"
    data.write_text(json.dumps({"id": "x", "prompt": "p"}), encoding="utf-8")
    cfg = Cfg({"generator": {"provider": "seedream"}, "runs": {"dir": str(tmp_path / "runs")}})
    captured = {}
    def gen(config, provider):
        assert config.generator.provider == provider == "qwenimage"
        return FakeGenerator()
    class Runner:
        def __init__(self, *args):
            pass
        def run(self, prompt, pid, **kwargs):
            captured["task"] = (prompt, pid)
    def meta(*args, **kwargs):
        captured["meta"] = kwargs
    monkeypatch.setattr(sys, "argv", ["runagent", "--exp", "offline", "--generator", "qwenimage", "--data", str(data), "--limit", "1"])
    monkeypatch.setattr(runagent, "load_cfg", lambda _: cfg)
    monkeypatch.setattr(runagent, "build_generator", gen)
    monkeypatch.setattr(runagent, "build_chat", lambda _: object())
    monkeypatch.setattr(runagent, "write_meta", meta)
    monkeypatch.setattr(runagent, "Harness", Runner)
    runagent.main()
    assert captured["task"] == ("p", "x") and captured["meta"]["prompt_ids"] == ["x"]
