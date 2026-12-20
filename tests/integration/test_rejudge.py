"""Saved-image judge checks run without image generation or API access."""

import json

import pytest

from src.core.config import Cfg
from tools import rejudge


@pytest.mark.parametrize("failed", [False, True])
def test_rejudge_saves_one_attempt_and_original_comparison(tmp_path, monkeypatch, failed):
    trajectory = tmp_path / "trajectories" / "sample.json"
    trajectory.parent.mkdir()
    image = tmp_path / "images" / "initial.png"
    image.parent.mkdir()
    image.write_bytes(b"offline-fixture")
    constraint = {"id": "c1", "type": "count", "text": "One chair", "subject": "chair",
                  "params": {"mode": "exact", "n": 1},
                  "subject_id": "", "reference_id": "", "object_id": ""}
    trajectory.write_text(json.dumps({"prompt_id": "sample", "prompt": "one chair",
        "constraints": [constraint], "rounds": [{"round_no": 0, "local": "images/initial.png",
        "verdicts": [{"constraint_id": "c1", "state": "violated"}]}]}), encoding="utf-8")
    monkeypatch.setattr(rejudge, "load", lambda _: Cfg({"judge": {"model": "offline"}}))
    class FakeChat:
        model = "offline"
        def vision_json(self, prompt, image_ref):
            assert image_ref == str(image.resolve())
            self.ledger.add_call()
            if failed:
                import requests
                raise requests.Timeout("offline")
            return {"verdicts": []}
    monkeypatch.setattr(rejudge, "build_chat", lambda _: FakeChat())
    output = tmp_path / "result"
    code = rejudge.main(["--trajectory", str(trajectory), "--output", str(output)])
    report = json.loads((output / "result.json").read_text(encoding="utf-8"))
    assert code == int(failed)
    assert report["ledger"]["calls"] == 1
    assert report["ledger"]["exec"] == 0
    assert report["old_verdicts"][0]["state"] == "violated"
    assert len(report["traces"][0]["attempts"]) == 1
    assert report["format_repair"] is False
