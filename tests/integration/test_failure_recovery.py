"""Functional regression tests; shared setup lives in tests.support."""

import json
import pytest
from src.agent.harness import Harness
from src.agent.loop import AgentLoop
from src.agent.loop_policy import LoopPolicy
from src.agent.runstate import Workspace
from src.agent.tools import build_tools
from src.core.errors import HarnessError
from src.core.ledger import Ledger
from src.data.constraints import Constraint, Type
from src.verifier.state import State, Verdict
from tests.fakes import FakeGenerator, FakeJudge, FakeParser
from tests.support import ScriptedChat, action_constraint, check_observation, make_cfg, one_count_constraint_list, parsed_verdict


def test_successful_retry_and_unknown_tool_are_auditable(monkeypatch):
    monkeypatch.setattr("src.agent.loop.time.sleep", lambda _: None)
    ws = Workspace("p", constraints=one_count_constraint_list(), final_image="fake://initial")
    class FailOnce(FakeGenerator):
        def edit(self, image, instruction):
            self.n += 1
            if self.n == 1:
                raise ConnectionError("temporary")
            return "fake://done"
    tools = build_tools({"gen": FailOnce(), "judge": FakeJudge(), "constraints": one_count_constraint_list})
    chat = ScriptedChat([{"tool_calls": [{"name": "unknown", "arguments": {}}]},
                         {"tool_calls": [{"name": "edit", "arguments": {
                             "image": "fake://initial", "constraint_id": "c1"}}]},
                         {"tool_calls": []}])
    out = AgentLoop(chat, tools, LoopPolicy(action_budget=2)).run(ws, "s")
    assert out["stop_reason"] == "budget_exhausted" and ws.ledger.exec == 2
    events = ws.ledger.events
    assert any(e.get("reason") == "unknown_tool" for e in events)
    assert any(e["event"] == "tool_attempt_failed" and e["attempt"] == 1 for e in events)
    assert any(e["event"] == "tool_attempt_succeeded" and e["attempt"] == 2 for e in events)
    assert out["history"] is ws.tool_history


def test_exception_keeps_prior_history_and_verified_final(tmp_path, monkeypatch):
    def explode(*args, **kwargs):
        raise RuntimeError("absorb interrupted")
    monkeypatch.setattr(AgentLoop, "_absorb", explode)
    chat = ScriptedChat([{"tool_calls": [{"name": "edit", "arguments": {
        "image": "fake://img_1", "constraint_id": "c1"}}]}])
    h = Harness(FakeGenerator(), FakeJudge(ok_every=999), FakeParser(one_count_constraint_list()), chat,
                make_cfg(mode="loop", ablation={"no_rewrites": True}), str(tmp_path))
    ws = h.run("p", "p")
    assert ws.stop_reason == "error" and ws.final_image == "fake://img_1"
    assert any(h.get("tool") == "edit" for h in ws.tool_history)
    assert any(e["event"] == "run_exception" for e in ws.ledger.events)
    saved = json.loads((tmp_path / "trajectories/p.json").read_text(encoding="utf-8"))
    assert saved["tool_history"] and saved["selected_round_id"] == "round_0"


@pytest.mark.parametrize("recovery", ["auto", "manual", "unverified"])
def test_restoration_keeps_image_feedback_and_budget_consistent(tmp_path, recovery):
    constraints = one_count_constraint_list() + [Constraint("c2", Type.ATTRIBUTE, "red cat", "cat")]
    class Judge:
        def __init__(self):
            self.calls = 0
        def verify(self, image, constraints):
            self.calls += 1
            if image.endswith("2") and recovery == "unverified":
                raise TimeoutError("no verdict")
            state = State.VIO if image.endswith("2") and recovery == "auto" else State.SAT
            return [Verdict("c1", state), Verdict("c2", State.VIO)]
    script = [{"tool_calls": [{"name": "edit", "arguments": {
        "image": "fake://img_1", "constraint_id": "c2"}}]}]
    if recovery == "manual":
        script += [{"tool_calls": [{"name": "rollback", "arguments": {"round_no": 0}}]},
                   {"tool_calls": [{"name": "edit", "arguments": {
                       "image": "fake://img_1", "constraint_id": "c2", "strategy": "layout"}}]}]
    judge = Judge()
    budget = 3 if recovery == "manual" else 2
    h = Harness(FakeGenerator(), judge, FakeParser(constraints), ScriptedChat(script),
                make_cfg(mode="loop", budget=budget, ablation={"no_rewrites": True}), str(tmp_path))
    ws = h.run("p", "p")
    assert ws.stop_reason == "budget_exhausted" and ws.ledger.exec == budget
    assert ws.final_image == ws.current_feedback["image"] == "fake://img_1"
    assert not ws.accepted and ws.final_verdicts
    assert judge.calls == budget  # 恢复缓存不额外判图。
    assert any(e["event"] == "image_restored" for e in ws.ledger.events)
    if recovery == "unverified":
        assert any(e["event"] == "candidate_unverified" for e in ws.ledger.events)


def test_mirror_exception_preserves_checkpoint(tmp_path, monkeypatch):
    h = Harness(FakeGenerator(), FakeJudge(ok_every=1), FakeParser(one_count_constraint_list()), None,
                make_cfg(), str(tmp_path))
    def fail(*args):
        raise OSError("download interrupted")
    monkeypatch.setattr(h, "_mirror_rounds", fail)
    ws = h.run("p", "p")
    saved = json.loads((tmp_path / "trajectories/p.json").read_text(encoding="utf-8"))
    assert ws.accepted and saved["accepted"] and saved["final_verdicts"]
    assert any(e["event"] == "mirror_failed" for e in saved["events"])


def test_atomic_save_failure_is_explicit(tmp_path, monkeypatch):
    ledger = Ledger()
    h = Harness(FakeGenerator(), FakeJudge(ok_every=1), FakeParser(one_count_constraint_list()), None,
                make_cfg(), str(tmp_path), ledger=ledger)
    def fail(*args):
        raise OSError("disk denied")
    monkeypatch.setattr("src.agent.harness.os.replace", fail)
    with pytest.raises(HarnessError) as err:
        h.run("p", "p")
    assert err.value.code == "save_failed"
    assert ledger.events[-1]["event"] == "save_failed"


def test_failed_restore_callback_keeps_events_and_final_consistent(tmp_path, monkeypatch):
    def fail_restore(self, st, ws, image, reason):
        ws.ledger.record("restore_attempted", image=image, reason=reason)
        raise RuntimeError("restore callback interrupted")
    monkeypatch.setattr(AgentLoop, "_restore", fail_restore)
    class Judge:
        def verify(self, image, constraints):
            if image.endswith("2"):
                raise TimeoutError("verification unavailable")
            return [Verdict("c1", State.VIO)]
    chat = ScriptedChat([{"tool_calls": [{"name": "edit", "arguments": {
        "image": "fake://img_1", "constraint_id": "c1"}}]}])
    h = Harness(FakeGenerator(), Judge(), FakeParser(one_count_constraint_list()), chat,
                make_cfg(mode="loop", ablation={"no_rewrites": True}), str(tmp_path))
    ws = h.run("p", "p")
    assert ws.stop_reason == "error" and ws.final_image == ws.current_feedback["image"]
    assert ws.final_image == "fake://img_1" and ws.tool_history
    assert any(e["event"] == "run_exception" for e in ws.ledger.events)


def test_loop_restores_best_on_target_subcondition_loss_without_full_state_change(tmp_path):
    from src.agent.harness import Harness
    from tests.support import make_cfg
    from tests.fakes import FakeGenerator, FakeParser
    from tests.support import ScriptedChat
    class Judge:
        def __init__(self):
            self.calls = 0
        def verify(self, image, constraints):
            self.calls += 1
            return [parsed_verdict(action_constraint(), check_observation(("supported", "supported" if image.endswith("1") else "unclear", "contradicted")), "violated")]
    chat = ScriptedChat([{"tool_calls": [{"name": "edit", "arguments": {
        "image": "fake://img_1", "constraint_id": "c1", "strategy": "pose"}}]}])
    gen, judge = FakeGenerator(), Judge()
    ws = Harness(gen, judge, FakeParser([action_constraint()]), chat,
                 make_cfg(mode="loop", budget=2, ablation={"no_rewrites": True}), str(tmp_path)).run("task", "subcondition")
    assert ws.final_image == "fake://img_1" and ws.current_feedback["image"] == ws.final_image
    assert any(e["event"] == "image_restored" and e["reason"] == "auto_rollback" for e in ws.ledger.events)
    assert judge.calls == 2 and gen.n == ws.ledger.exec == 2
