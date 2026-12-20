"""Functional regression tests; shared setup lives in tests.support."""

import json
import pytest
from src.agent.harness import Harness
from src.agent.loop import AgentLoop, LoopState, build_system_prompt, tool_declarations
from src.agent.loop_policy import LoopPolicy, clamp_context
from src.runstate import Round, Workspace
from src.agent.tools import build_tools
from src.core.errors import BudgetExceeded, HarnessError
from src.data.constraints import Constraint, Type
from tests.fakes import FakeGenerator, FakeJudge, FakeParser
from tests.support import ScriptedChat, action_constraint, chase_constraint, check_observation, make_cfg, parsed_verdict


def _cons():
    return [Constraint("c1", Type.COUNT, "t", "cat", {"mode": "exist", "n": 1})]


def _ws():
    ws = Workspace("p")
    ws.constraints = _cons()
    ws.final_image = "fake://img_1"
    return ws


def _tools():
    return build_tools({"gen": FakeGenerator(), "judge": FakeJudge(ok_every=3),
                        "constraints": _cons, "rounds": lambda: []})


def _policy(**kw):
    p = LoopPolicy(action_budget=kw.pop("action_budget", 8), **kw)
    p.observe(0.5)
    p.best_image = "fake://img_1"
    return p


def test_system_prompt_loaded_from_skills():
    text = build_system_prompt()
    assert "视觉导演" in text
    assert "generate" in text and "rollback" in text


@pytest.mark.parametrize("failure", ["recover", "network", "format"])
def test_decision_request_retries_network_once_only(monkeypatch, failure):
    monkeypatch.setattr("src.core.retry.time.sleep", lambda _: None)
    ws = _ws()
    class Chat:
        calls = 0
        def complete_json(self, system, user):
            self.calls += 1
            if failure == "format":
                raise ValueError("malformed decision")
            if failure == "recover" and self.calls == 2:
                return {"tool_calls": []}
            raise ConnectionError("proxy disconnected")
    chat = Chat()
    loop = AgentLoop(chat, _tools(), _policy())
    result = loop._ask_model([], ws)
    assert chat.calls == (1 if failure == "format" else 2)
    assert (result is not None) == (failure == "recover")
    attempts = [e for e in ws.ledger.events if e["event"] == "decision_request_attempt"]
    assert len(attempts) == chat.calls
    if failure != "recover":
        assert any(e["event"] == "decision_failed" for e in ws.ledger.events)


def test_tool_declarations():
    names = {d["name"] for d in tool_declarations(_tools())}
    assert names == {"generate", "edit", "inspect", "compare", "rollback", "give_up"}


def test_budget_exhausted():
    p = _policy(action_budget=2)
    p.actions = 2
    try:
        p.check_tool(_tools()["edit"], {"image": "i", "instruction": "x"})
    except BudgetExceeded as e:
        assert e.code == "exec_budget"
        return
    raise AssertionError


def test_read_calls_are_counted_not_capped():
    """只读查询不再设硬上限，只记账并拒绝重复查询。"""
    p = _policy()
    tools = _tools()
    for cid in ("c1", "c2", "c3", "c4", "c5"):
        p.check_tool(tools["inspect"], {"image": "i", "constraint_ids": [cid]})
        p.after_tool(tools["inspect"], {"image": "i", "constraint_ids": [cid]})
    assert p.read_calls == 5
    try:
        p.before_tool("inspect", {"image": "i", "constraint_ids": ["c1"]})
    except HarnessError as e:
        assert e.code == "duplicate_call"
        return
    raise AssertionError


def test_no_progress_stops_loop():
    """连续无新图才终止，轮次本身不设上限。"""
    p = LoopPolicy(max_idle_turns=3)
    for _ in range(3):
        p.check_turn()
        p.note_idle()
    try:
        p.check_turn()
    except BudgetExceeded as e:
        assert e.code == "no_progress"
        return
    raise AssertionError


def test_progress_resets_idle():
    p = LoopPolicy(max_idle_turns=2)
    p.check_turn()
    p.note_idle()
    p.note_progress()
    p.check_turn()
    assert p.idle_turns == 0


def test_generate_blocked_when_healthy():
    """有进展空间时不允许 generate 推倒重来。"""
    p = _policy()
    try:
        p.before_tool("generate", {"prompt": "x"})
    except HarnessError as e:
        assert e.code == "generate_too_early"
        return
    raise AssertionError


def test_generate_allowed_when_stalled():
    p = _policy(max_stall_rounds=1)
    p.observe(0.5)
    p.observe(0.5)
    assert p.stalled
    assert p.before_tool("generate", {"prompt": "x"})


def test_generate_quota_one():
    p = _policy(max_stall_rounds=1)
    p.observe(0.5)
    p.observe(0.5)
    p.before_tool("generate", {"prompt": "a"})
    p.after_tool(_tools()["generate"], {"prompt": "a"})
    assert p.generates == 1
    try:
        p.before_tool("generate", {"prompt": "b"})
    except HarnessError as e:
        assert e.code == "generate_budget"
        return
    raise AssertionError


def test_edit_always_allowed_when_fresh():
    p = _policy()
    assert p.before_tool("edit", {"image": "i", "instruction": "Change it"})


def test_stalled_does_not_block_edit():
    """停滞只给提示，不能堵死 edit——否则模型无路可走。"""
    p = _policy(max_stall_rounds=1)
    p.observe(0.5, 2)
    p.observe(0.5, 2)
    assert p.stalled
    assert p.before_tool("edit", {"image": "i", "instruction": "Try a brand new angle"})
    assert "generate" in p.hint() or "rollback" in p.hint()


def test_edit_same_instruction_once():
    p = _policy()
    args = {"image": "i", "instruction": "same"}
    p.before_tool("edit", args)
    p.after_tool(_tools()["edit"], args)
    try:
        p.before_tool("edit", args)
    except HarnessError as e:
        assert e.code == "edit_repeat"
        return
    raise AssertionError


def test_stall_and_degrade():
    p = LoopPolicy(max_stall_rounds=2)
    p.observe(0.8)
    p.observe(0.8)
    p.observe(0.8)
    assert p.stalled
    p.observe(0.3)
    assert p.degraded


def test_hint_text():
    p = _policy()
    p.observe(0.8)
    p.observe(0.8)
    p.observe(0.2)
    assert "rollback" in p.hint()


def test_status_mentions_budget_and_generate():
    chat = ScriptedChat([{"tool_calls": []}])
    AgentLoop(chat, _tools(), _policy()).run(_ws(), "s")
    assert "当前覆盖率" in chat.seen[0]
    assert "generate" in chat.seen[0]


def test_loop_runs_edit_and_updates_image():
    ws = _ws()
    chat = ScriptedChat([{"tool_calls": [{"name": "edit", "arguments": {
        "image": "fake://img_1", "constraint_id": "c1", "instruction": "Change the cat"}}]},
        {"tool_calls": []}])
    out = AgentLoop(chat, _tools(), _policy(action_budget=4)).run(ws, "s")
    assert out["actions"] == 1
    assert out["final_image"].startswith("fake://")
    assert out["stop_reason"] == "model_finished"


def test_loop_stops_on_budget():
    ws = _ws()
    verbs = ["redesign", "recolor", "reshape", "relocate", "repaint"]
    script = [{"tool_calls": [{"name": "edit", "arguments": {
        "image": "fake://img_1", "constraint_id": "c1", "strategy": ["pose", "layout", "emphasize", "pose", "layout"][verbs.index(v)], "instruction": f"{v} the cat completely"}}]}
        for v in verbs]
    out = AgentLoop(ScriptedChat(script), _tools(), _policy(action_budget=2)).run(ws, "s")
    assert out["stop_reason"] == "budget_exhausted"
    assert out["actions"] == 2


def test_normalize_instruction_catches_paraphrase():
    from src.agent.loop_policy import normalize_instruction as n
    a = n("Change the pattern on the raccoons' fur to bold stripes")
    b = n("Change the pattern on the raccoon fur so it has bold stripes")
    assert a == b


def test_similar_instruction_rejected():
    p = _policy()
    tools = _tools()
    a1 = {"image": "i", "instruction": "Change the pattern on the raccoons' fur to bold stripes"}
    a2 = {"image": "i", "instruction": "Change the pattern on the raccoon fur so it has bold stripes"}
    p.before_tool("edit", a1)
    p.after_tool(tools["edit"], a1)
    try:
        p.before_tool("edit", a2)
    except HarnessError as e:
        assert e.code == "edit_repeat"
        return
    raise AssertionError


def test_loop_rejects_early_generate():
    ws = _ws()
    chat = ScriptedChat([{"tool_calls": [{"name": "generate", "arguments": {"prompt": "p"}}]},
                         {"tool_calls": []}])
    out = AgentLoop(chat, _tools(), _policy(action_budget=4)).run(ws, "s")
    assert out["actions"] == 0
    assert next(h for h in out["history"] if "result" in h)["result"]["error"] == "generate_too_early"


def test_identical_precheck_rejection_stops_after_one_adjustment_opportunity():
    call = {"tool_calls": [{"name": "generate", "arguments": {"prompt": "p"}}]}
    chat = ScriptedChat([call] * 8)
    ws = _ws()
    out = AgentLoop(chat, _tools(), _policy(action_budget=4)).run(ws, "s")
    assert out["stop_reason"] == "repeated_rejection" and chat.calls == 2
    assert out["actions"] == ws.ledger.exec == 0


@pytest.mark.parametrize("change", ["arguments", "evidence", "parent", "budget"])
def test_rejection_memory_changes_with_relevant_context(change):
    from copy import deepcopy
    from src.agent.loop import LoopState
    loop = AgentLoop(None, {}, _policy())
    ws = _ws()
    ws.current_feedback = {"verdicts": [{"constraint_id": "c1", "state": "violated"}]}
    st = LoopState(loop.policy, current_image=ws.final_image)
    args = {"image": ws.final_image, "constraint_id": "c1", "strategy": "pose"}
    def reject():
        return loop._remember_rejection(st, ws, "edit", args, {"code": "invalid_arguments"})
    assert reject() is None
    if change == "arguments":
        args["strategy"] = "layout"
    elif change == "evidence":
        ws.current_feedback = deepcopy(ws.current_feedback)
        ws.current_feedback["verdicts"][0]["evidence"] = "new observation"
    elif change == "parent":
        args["image"] = "new-parent"
    else:
        loop.policy.actions += 1
    assert reject() is None
    assert reject() == "repeated_rejection"


def test_no_repair_targets_stops_without_forcing_an_image_attempt():
    from src.agent.loop import LoopState
    loop = AgentLoop(None, {}, _policy())
    ws = _ws()
    ws.current_feedback = {"verdicts": [{"constraint_id": "c1", "state": "uncertain",
                                       "observation_status": "invalid", "issues": ["missing_checks"]}]}
    st = LoopState(loop.policy, current_image=ws.final_image)
    reject = {"code": "unreliable_target_feedback"}
    assert loop._remember_rejection(st, ws, "edit", {}, reject) == "no_repair_targets"
    assert not reject["repairable"] and reject["report_errors"][0]["constraint_id"] == "c1"
    assert ws.ledger.exec == 0


def test_loop_rejects_fabricated_url():
    ws = _ws()
    chat = ScriptedChat([{"tool_calls": [{"name": "edit", "arguments": {
        "image": "https://example.com/x.jpg", "instruction": "x"}}]},
        {"tool_calls": []}])
    out = AgentLoop(chat, _tools(), _policy(action_budget=2)).run(ws, "s")
    assert out["actions"] == 0
    assert next(h for h in out["history"] if "result" in h)["result"]["error"] == "invalid_image"


def test_loop_rejects_give_up_before_trying():
    ws = _ws()
    chat = ScriptedChat([{"tool_calls": [{"name": "give_up", "arguments": {"reason": "懒得改"}}]},
                         {"tool_calls": []}])
    out = AgentLoop(chat, _tools(), _policy(action_budget=2)).run(ws, "s")
    assert next(h for h in out["history"] if "result" in h)["result"]["error"] == "give_up_too_early"


def test_loop_give_up_after_attempt():
    ws = _ws()
    chat = ScriptedChat([
        {"tool_calls": [{"name": "edit", "arguments": {
            "image": "fake://img_1", "constraint_id": "c1", "instruction": "x"}}]},
        {"tool_calls": [{"name": "give_up", "arguments": {"reason": "改不动了"}}]},
    ])
    out = AgentLoop(chat, _tools(), _policy(action_budget=4)).run(ws, "s")
    assert out["stop_reason"] == "model_gave_up"


def test_loop_retries_retryable_error():
    calls = {"n": 0}

    def flaky(**kw):
        calls["n"] += 1
        if calls["n"] == 1:
            raise ConnectionError("temporary")
        return {"image": "fake://ok"}

    tools = _tools()
    tools["edit"].execute = flaky
    ws = _ws()
    chat = ScriptedChat([{"tool_calls": [{"name": "edit", "arguments": {
        "image": "fake://img_1", "constraint_id": "c1", "instruction": "x"}}]}, {"tool_calls": []}])
    import src.agent.loop as loopmod
    loopmod.RETRY_BACKOFF = 0
    out = AgentLoop(chat, tools, _policy(action_budget=4)).run(ws, "s")
    assert calls["n"] == 2
    assert out["final_image"] == "fake://ok"


def test_loop_no_retry_on_terminal():
    calls = {"n": 0}

    def boom(**kw):
        calls["n"] += 1
        raise ValueError("bad")

    tools = _tools()
    tools["edit"].execute = boom
    ws = _ws()
    chat = ScriptedChat([{"tool_calls": [{"name": "edit", "arguments": {
        "image": "fake://img_1", "constraint_id": "c1", "instruction": "x"}}]}, {"tool_calls": []}])
    AgentLoop(chat, tools, _policy(action_budget=4)).run(ws, "s")
    assert calls["n"] == 1
    assert ws.errors


def test_loop_handles_unknown_tool():
    out = AgentLoop(ScriptedChat([{"tool_calls": [{"name": "nope", "arguments": {}}]},
                                  {"tool_calls": []}]),
                    _tools(), _policy()).run(_ws(), "s")
    assert out["stop_reason"] == "model_finished"


def test_loop_rollback_changes_image():
    ws = _ws()
    ws.rounds = [Round(1, "fake://old", [], {})]
    tools = build_tools({"gen": FakeGenerator(), "judge": FakeJudge(ok_every=3),
                         "constraints": _cons, "rounds": lambda: ws.rounds})
    chat = ScriptedChat([{"tool_calls": [{"name": "rollback", "arguments": {"round_no": 1}}]},
                         {"tool_calls": []}])
    out = AgentLoop(chat, tools, _policy(action_budget=2)).run(ws, "s")
    assert out["final_image"] == "fake://old"


def test_clamp_context_trims():
    msgs = [{"role": "user", "content": "x" * 100}]
    for _ in range(20):
        msgs.append({"role": "tool", "content": "y" * 5000})
    assert sum(1 for m in clamp_context(msgs, 20000) if m.get("_trimmed")) > 0


def test_harness_loop_requires_chat(tmp_path):
    from tests.support import make_cfg
    try:
        Harness(FakeGenerator(), FakeJudge(), None, None, make_cfg(mode="loop"), str(tmp_path))
    except ValueError:
        return
    raise AssertionError


def test_harness_loop_mode_runs(tmp_path):
    from tests.support import make_cfg
    from tests.fakes import FakeParser

    chat = ScriptedChat([{"tool_calls": [{"name": "edit", "arguments": {
        "image": "fake://img_1", "constraint_id": "c1", "instruction": "x"}}]}, {"tool_calls": []}])
    h = Harness(FakeGenerator(), FakeJudge(ok_every=999), FakeParser(), chat,
                make_cfg(mode="loop", budget=4), str(tmp_path))
    h.run("一只猫", "p1")
    traj = json.loads((tmp_path / "trajectories" / "p1.json").read_text(encoding="utf-8"))
    assert traj["mode"] == "loop"
    assert traj["strategy"] == "model"


def test_original_task_survives_history_truncation():
    ws = Workspace("ORIGINAL", constraints=[chase_constraint()], final_image="fake://1")
    ws.current_feedback = {"blocking": ["c1"], "verdicts": [{"evidence": "LATEST"}]}
    chat = ScriptedChat([{"tool_calls": []}])
    loop = AgentLoop(chat, {}, LoopPolicy())
    loop._ask_model([{"role": "tool", "content": str(i)} for i in range(20)], ws)
    payload = json.loads(chat.seen[0])
    assert payload["固定任务"]["prompt"] == "ORIGINAL"
    assert payload["最新完整反馈"]["verdicts"][0]["evidence"] == "LATEST"


def test_success_stops_remaining_calls(tmp_path):
    chat = ScriptedChat([{"tool_calls": [
        {"name": "edit", "arguments": {"image": "fake://img_1", "constraint_id": "c1"}},
        {"name": "edit", "arguments": {"image": "fake://img_1", "constraint_id": "c1"}},
    ]}])
    gen = FakeGenerator()
    h = Harness(gen, FakeJudge(ok_every=2), FakeParser(), chat,
                make_cfg(mode="loop"), str(tmp_path))
    ws = h.run("p", "p")
    assert ws.accepted and gen.n == 2
    assert ws.final_image == "fake://img_2"
    assert len(ws.tool_history) == 2  # 一次决策 + 一次执行


def test_one_image_budget_does_not_ask_model(tmp_path):
    chat = ScriptedChat([])
    gen = FakeGenerator()
    h = Harness(gen, FakeJudge(ok_every=999), FakeParser(), chat,
                make_cfg(mode="loop", budget=1), str(tmp_path))
    ws = h.run("p", "p")
    assert ws.ledger.exec == gen.n == 1
    assert chat.calls == 0 and ws.stop_reason == "budget_exhausted"


def test_unverified_image_restores_verified_candidate(tmp_path):
    class FailNewJudge(FakeJudge):
        def verify(self, image_ref, constraints):
            if image_ref.endswith("2"):
                raise TimeoutError("judge unavailable")
            return super().verify(image_ref, constraints)
    chat = ScriptedChat([{"tool_calls": [{"name": "edit", "arguments": {
        "image": "fake://img_1", "constraint_id": "c1"}}]}, {"tool_calls": []}])
    h = Harness(FakeGenerator(), FailNewJudge(ok_every=999), FakeParser(), chat,
                make_cfg(mode="loop"), str(tmp_path))
    ws = h.run("p", "p")
    assert ws.final_image == "fake://img_1" and not ws.accepted
    assert len(ws.rounds) == 1
    assert ws.current_feedback["image"] == "fake://img_1"
    assert any("verify_failed" in e for e in ws.errors)


def test_decision_turn_cap_counts_read_only_turns():
    p = LoopPolicy(max_model_turns=2)
    p.check_turn()
    p.check_turn()
    with pytest.raises(BudgetExceeded, match="轮数"):
        p.check_turn()


def test_offline_loop_changes_strategy_and_branches_without_extra_calls(tmp_path):
    from src.agent.harness import Harness
    from tests.support import make_cfg
    from tests.fakes import FakeGenerator, FakeParser
    from tests.support import ScriptedChat
    c = action_constraint("abstract agent")
    class Judge:
        def __init__(self):
            self.calls = 0
        def verify(self, image, constraints):
            self.calls += 1
            return [parsed_verdict(c, check_observation(("supported", "unclear", "contradicted")), "violated")]
    def edit(image, strategy):
        return {"tool_calls": [{"name": "edit", "arguments": {
            "image": image, "constraint_id": "c1", "strategy": strategy}}]}
    chat = ScriptedChat([
        edit("fake://img_1", "pose"), edit("fake://img_2", "pose"),
        edit("fake://img_3", "pose"),  # 被跨URL停滞规则拒绝，不消耗图像请求。
        edit("fake://img_1", "layout"),  # 从已有父图分支，共享原额度。
    ])
    gen, judge = FakeGenerator(), Judge()
    h = Harness(gen, judge, FakeParser([c]), chat,
                make_cfg(mode="loop", budget=4), str(tmp_path))
    ws = h.run("generic action", "offline")
    assert ws.stop_reason == "budget_exhausted" and gen.n == ws.ledger.exec == 4
    assert judge.calls == 4  # 没有隐式重判、额外质量或相似度模型调用。
    assert any(e.get("reason") == "target_stalled" for e in ws.ledger.events)
    assert any(r.parent_image == "fake://img_1" and r.action.get("arguments", {}).get("strategy") == "layout"
               for r in ws.rounds)
    assert ws.selection_notes["quality"] == "not_evaluated"


def test_loop_best_image_uses_same_progress_ranking_as_final_selection(tmp_path):
    from src.agent.harness import Harness
    from tests.support import make_cfg
    from tests.fakes import FakeGenerator, FakeParser
    from tests.support import ScriptedChat
    c = action_constraint("person")
    class Judge:
        def verify(self, image, constraints):
            state = "supported" if image.endswith("2") else "unclear"
            return [parsed_verdict(c, check_observation(("supported", state, "contradicted")), "violated")]
    chat = ScriptedChat([{"tool_calls": [{"name": "edit", "arguments": {
        "image": "fake://img_1", "constraint_id": "c1", "strategy": "pose"}}]}])
    h = Harness(FakeGenerator(), Judge(), FakeParser([c]), chat,
                make_cfg(mode="loop", budget=2), str(tmp_path))
    ws = h.run("visible action", "offline")
    assert not ws.accepted and ws.final_image == "fake://img_2"
    assert ws.selection_notes["selected_round"] == 1


def _recover_setup(**policy_kw):
    from src.core.execution import ImageExecutor
    from src.core.ledger import Ledger
    gen = FakeGenerator()
    gen.n = 1  # next generate returns fake://img_2
    ledger = Ledger()
    policy = LoopPolicy(action_budget=4, **policy_kw)
    policy.executor = ImageExecutor(gen, ledger, 4)
    policy.blocking_count = 1
    ws = Workspace("p", ledger=ledger)
    tools = build_tools({"gen": gen, "judge": FakeJudge(), "constraints": lambda: [],
                         "rounds": lambda: []})
    loop = AgentLoop(None, tools, policy)
    loop.workspace = ws
    loop._initial_exec = 0
    loop.on_verdict = lambda image, kind, args: {
        "verified": True, "image": image, "coverage": 0.5,
        "blocking": ["c1"], "unlocalizable": 0, "accepted": False}
    st = LoopState(policy, current_image="fake://img_1")
    st.known_images.add("fake://img_1")
    return loop, st, ws, gen, policy


def test_stuck_recovery_spends_one_attempt_on_a_fresh_base():
    loop, st, ws, gen, policy = _recover_setup()
    assert loop._try_recover(st, ws)
    assert gen.n == 2 and st.current_image == "fake://img_2"
    assert policy.generates == 1 and policy.stall == 0
    assert any(e["event"] == "stuck_recovery" for e in ws.ledger.events)


def test_stuck_recovery_skipped_when_generate_quota_is_spent():
    loop, st, ws, gen, policy = _recover_setup()
    policy.generates = policy.generate_quota()
    assert not loop._try_recover(st, ws)
    assert gen.n == 1 and st.current_image == "fake://img_1"


def test_stuck_recovery_skipped_without_blocking_constraints():
    loop, st, ws, gen, policy = _recover_setup()
    policy.blocking_count = 0
    assert not loop._try_recover(st, ws)
    assert gen.n == 1


def test_edit_arguments_flat_plan_fields_are_normalized():
    from src.agent.loop import _normalize_edit_args
    args, moved = _normalize_edit_args("edit", {
        "image": "fake://img_1", "constraint_id": "c1", "edit_mode": "local",
        "strategy": "layout", "operation": "adjust_count", "target_role": "subject",
        "scope": {"mode": "all"}})
    assert args["plan"] == {"operation": "adjust_count", "target_role": "subject",
                            "scope": {"mode": "all"}}
    assert sorted(moved) == ["operation", "scope", "target_role"]
    assert "operation" not in args and args["edit_mode"] == "local"


def test_edit_arguments_details_inside_plan_are_normalized():
    from src.agent.loop import _normalize_edit_args
    args, moved = _normalize_edit_args("edit", {
        "image": "fake://img_1", "constraint_id": "c1",
        "plan": {"operation": "adjust_count", "target_role": "subject",
                 "scope": {"mode": "all"}, "details": {"pose": "clear"}}})
    assert args["details"] == {"pose": "clear"}
    assert "details" not in args["plan"]
    assert moved == ["details"]


def test_rejected_turns_do_not_consume_decision_turns():
    chat = ScriptedChat([
        {"tool_calls": [{"name": "edit", "arguments": {"image": "fake://img_1"}}]},
        {"tool_calls": [{"name": "edit", "arguments": {
            "image": "fake://img_1", "constraint_id": "c1", "strategy": "bogus"}}]},
        {"tool_calls": []},
    ])
    out = AgentLoop(chat, _tools(), _policy(max_model_turns=2)).run(_ws(), "s")
    assert out["stop_reason"] == "model_finished"


def test_flat_plan_edit_executes_through_loop(tmp_path):
    from tests.support import make_cfg
    chat = ScriptedChat([
        {"tool_calls": [{"name": "edit", "arguments": {
            "image": "fake://img_1", "constraint_id": "c1", "strategy": "layout",
            "edit_mode": "whole", "operation": "adjust_count", "target_role": "subject",
            "scope": {"mode": "all"}}}]},
        {"tool_calls": []},
    ])
    gen = FakeGenerator()
    h = Harness(gen, FakeJudge(ok_every=999), FakeParser(), chat,
                make_cfg(mode="loop", budget=4), str(tmp_path))
    ws = h.run("p", "p")
    assert gen.n == 2
    assert not any(e.get("reason") == "invalid_arguments" for e in ws.ledger.events)
    assert any(e.get("event") == "tool_args_normalized" for e in ws.ledger.events)
