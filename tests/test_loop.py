import json

from src.agent.harness import Harness
from src.agent.loop import AgentLoop, build_system_prompt, tool_declarations
from src.agent.loop_policy import LoopPolicy, clamp_context
from src.agent.runstate import Round, Workspace
from src.agent.tools import build_tools
from src.core.errors import BudgetExceeded, HarnessError
from src.data.constraints import Constraint, Type
from tests.fakes import FakeGenerator, FakeJudge


class ScriptedChat:
    """按预设脚本返回决策，模拟模型。"""

    def __init__(self, script):
        self.script = list(script)
        self.calls = 0
        self.seen = []

    def complete_json(self, system, user):
        self.calls += 1
        self.seen.append(user)
        if not self.script:
            return {"tool_calls": [], "notes": "结束"}
        return self.script.pop(0)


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


# ---------------------------------------------------------------- skills


def test_system_prompt_loaded_from_skills():
    text = build_system_prompt()
    assert "视觉导演" in text
    assert "generate" in text and "rollback" in text


def test_tool_declarations():
    names = {d["name"] for d in tool_declarations(_tools())}
    assert names == {"generate", "edit", "inspect", "compare", "rollback", "give_up"}


# ---------------------------------------------------------------- 预算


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


# ---------------------------------------------------------------- 进度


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


# ---------------------------------------------------------------- 循环


def test_loop_runs_edit_and_updates_image():
    ws = _ws()
    chat = ScriptedChat([{"tool_calls": [{"name": "edit", "arguments": {
        "image": "fake://img_1", "instruction": "Change the cat"}}]},
        {"tool_calls": []}])
    out = AgentLoop(chat, _tools(), _policy(action_budget=4)).run(ws, "s")
    assert out["actions"] == 1
    assert out["final_image"].startswith("fake://")
    assert out["stop_reason"] == "model_finished"


def test_loop_stops_on_budget():
    ws = _ws()
    verbs = ["redesign", "recolor", "reshape", "relocate", "repaint"]
    script = [{"tool_calls": [{"name": "edit", "arguments": {
        "image": "fake://img_1", "instruction": f"{v} the cat completely"}}]}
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
    assert out["history"][0]["result"]["error"] == "generate_too_early"


def test_loop_rejects_fabricated_url():
    ws = _ws()
    chat = ScriptedChat([{"tool_calls": [{"name": "edit", "arguments": {
        "image": "https://example.com/x.jpg", "instruction": "x"}}]},
        {"tool_calls": []}])
    out = AgentLoop(chat, _tools(), _policy(action_budget=2)).run(ws, "s")
    assert out["actions"] == 0
    assert out["history"][0]["result"]["error"] == "invalid_image"


def test_loop_rejects_give_up_before_trying():
    ws = _ws()
    chat = ScriptedChat([{"tool_calls": [{"name": "give_up", "arguments": {"reason": "懒得改"}}]},
                         {"tool_calls": []}])
    out = AgentLoop(chat, _tools(), _policy(action_budget=2)).run(ws, "s")
    assert out["history"][0]["result"]["error"] == "give_up_too_early"


def test_loop_give_up_after_attempt():
    ws = _ws()
    chat = ScriptedChat([
        {"tool_calls": [{"name": "edit", "arguments": {
            "image": "fake://img_1", "instruction": "x"}}]},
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
        "image": "fake://img_1", "instruction": "x"}}]}, {"tool_calls": []}])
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
        "image": "fake://img_1", "instruction": "x"}}]}, {"tool_calls": []}])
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


# ---------------------------------------------------------------- harness


def test_harness_loop_requires_chat(tmp_path):
    from tests.conftest import make_cfg
    try:
        Harness(FakeGenerator(), FakeJudge(), None, None, make_cfg(mode="loop"), str(tmp_path))
    except ValueError:
        return
    raise AssertionError


def test_harness_loop_mode_runs(tmp_path):
    from tests.conftest import make_cfg
    from tests.fakes import FakeParser

    chat = ScriptedChat([{"tool_calls": [{"name": "edit", "arguments": {
        "image": "fake://img_1", "instruction": "x"}}]}, {"tool_calls": []}])
    h = Harness(FakeGenerator(), FakeJudge(ok_every=999), FakeParser(), chat,
                make_cfg(mode="loop", budget=4), str(tmp_path))
    h.run("一只猫", "p1")
    traj = json.loads((tmp_path / "trajectories" / "p1.json").read_text(encoding="utf-8"))
    assert traj["mode"] == "loop"
    assert traj["strategy"] == "model"
