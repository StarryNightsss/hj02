"""Continuation preserves history and budget without regenerating an initial image."""
from pathlib import Path

from PIL import Image
import pytest

from src.agent.harness import Harness
from src.agent.recovery import claim_checkpoint, load_rule_checkpoint
from src.data.constraints import Constraint, Type
from src.verifier.state import State, Verdict
from tests.fakes import FakeParser
from tests.support import make_cfg


class Backend:
    def __init__(self, source, directory, fail):
        self.source, self.directory, self.fail = source, directory, fail
        self.generations = self.edits = 0

    def generate(self, prompt):
        self.generations += 1
        return str(self.source)

    def edit(self, image, instruction):
        self.edits += 1
        if self.fail:
            raise TimeoutError("transport interrupted")
        output = self.directory / f"edit_{self.edits}.png"
        Image.new("RGB", (64, 64), "blue").save(output)
        return str(output)


class Judge:
    def verify(self, image, constraints):
        return [Verdict("c1", State.SAT if Path(image).name.startswith("edit_") else State.VIO)]


def failed_source(tmp_path, monkeypatch):
    monkeypatch.setattr("src.core.retry.time.sleep", lambda _: None)
    source = tmp_path / "red.png"
    Image.new("RGB", (64, 64), "red").save(source)
    constraint = Constraint("c1", Type.ATTRIBUTE, "blue cat", "cat", {"attr": "color", "value": "blue"})
    cfg = make_cfg(mode="rule", budget=5)
    backend = Backend(source, tmp_path, True)
    directory = tmp_path / "old"
    ws = Harness(backend, Judge(), FakeParser([constraint]), None, cfg, str(directory)).run(
        "one blue cat", "task", "rule")
    assert ws.stop_reason == "generate_failed" and ws.ledger.exec == 3
    return directory / "trajectories/task.json", source, cfg


@pytest.mark.parametrize("fail_again", [False, True])
def test_rule_resume_retries_only_failed_edit_and_inherits_spent_budget(tmp_path, monkeypatch, fail_again):
    path, source, cfg = failed_source(tmp_path, monkeypatch)
    original = path.read_bytes()
    checkpoint = load_rule_checkpoint(path)
    backend = Backend(source, tmp_path, fail_again)
    ws = Harness(backend, Judge(), None, None, cfg, str(tmp_path / "new")).resume_rule(checkpoint)
    assert backend.generations == 0 and backend.edits == 1
    assert ws.ledger.exec == 4 and ws.budget == 5
    assert ws.accepted is (not fail_again)
    assert path.read_bytes() == original
    assert len([e for e in ws.ledger.events if e["event"] == "image_started"]) == 4
    if not fail_again:
        assert len(ws.rounds) == 2 and ws.rounds[-1].action["resumed_request"]


def test_one_checkpoint_cannot_fund_parallel_continuations(tmp_path, monkeypatch):
    path, _, _ = failed_source(tmp_path, monkeypatch)
    checkpoint = load_rule_checkpoint(path)
    claim_checkpoint(checkpoint, tmp_path / "new")
    with pytest.raises(FileExistsError):
        claim_checkpoint(checkpoint, tmp_path / "another")
