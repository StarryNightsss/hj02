import json

from src.agent.harness import Harness
from src.agent.loop import AgentLoop, build_system_prompt, tool_declarations
from src.agent.loop_policy import LoopPolicy, clamp_context
from src.agent.runstate import Round, Workspace
from src.agent.tools import build_tools
from src.core.errors import BudgetExceeded, HarnessError
from src.data.constraints import Constraint, Type
from tests.fakes import FakeGenerator
from tests.fakes import FakeJudge
from src.verifier.state import State, Verdict


class ScriptedChat:
    """按预设脚本返回决策，模拟模型。"""

    def __init__(self, script):
        self.script = list(script)
        self.calls = 0

    def complete_json(self, system, user):
        self.calls += 1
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


def test_system_prompt_loaded_from_skills():
    text = build_system_prompt()
    assert "视觉导演" in text
    assert "generate" in text and "rollback" in text


def test_tool_declarations():
    decls = tool_declarations(_tools())
    names = {d["name"] for d in decls}
    assert names == {"generate", "edit", "inspect", "compare", "rollback", "give_up"}
    for d in decls:
        assert d["description"] and d["parameters"]["type"] == "object"


def test_policy_budget_on_costly_tools():
    p = LoopPolicy(action_budget=2)
    tools = _tools()
    p.check_tool(tools["generate"], {"prompt": "a"})
    p.check_tool(tools["generate"], {"prompt": "b"})
    assert p.exhausted
    try:
        p.check_tool(tools["generate"], {"prompt": "c"})
    except BudgetExceeded as e:
        assert e.code == "exec_budget"
        return
    raise AssertionError


def test_policy_read_tool_not_costly():
    p = LoopPolicy(action_budget=1)
    tools = _tools()
    p.check_tool(tools["inspect"], {"image": "i", "constraint_ids": ["c1"]})
    assert p.actions == 0
    try:
        p.check_tool(tools["inspect"], {"image": "i", "constraint_ids": ["c1"]})
    except HarnessError as e:
        assert e.code == "duplicate_call"
        return
    raise AssertionError


def test_policy_whitelist():
    p = LoopPolicy(allow_names={"edit"})
    try:
        p.check_tool(_tools()["generate"], {"prompt": "x"})
    except HarnessError as e:
        assert e.code == "not_allowed"
        return
    raise AssertionError


def test_policy_turn_limit():
    p = LoopPolicy(max_model_turns=2)
    p.check_turn(); p.check_turn()
    try:
        p.check_turn()
    except BudgetExceeded as e:
        assert e.code == "turn_budget"
        return
    raise AssertionError


def test_clamp_context_trims_tool_results():
    msgs = [{"role": "user", "content": "x" * 100}]
    for i in range(20):
        msgs.append({"role": "tool", "content": "y" * 5000})
    out = clamp_context(msgs, 20000)
    assert sum(1 for m in out if m.get("_trimmed")) > 0


def test_loop_executes_tool_and_updates_image():
    ws = _ws()
    chat = ScriptedChat([{"tool_calls": [{"name": "generate", "arguments": {"prompt": "p"}}]},
                         {"tool_calls": []}])
    loop = AgentLoop(chat, _tools(), LoopPolicy(action_budget=4))
    out = loop.run(ws, "state")
    assert out["actions"] == 1
    assert out["final_image"].startswith("fake://")
    assert out["stop_reason"] == "model_finished"


def test_loop_stops_on_give_up_after_an_attempt():
    """give_up 只有在尝试过至少一次修复后才被允许。"""
    ws = _ws()
    chat = ScriptedChat([
        {"tool_calls": [{"name": "generate", "arguments": {"prompt": "p"}}]},
        {"tool_calls": [{"name": "give_up", "arguments": {"reason": "改不动了"}}]},
    ])
    loop = AgentLoop(chat, _tools(), LoopPolicy(action_budget=4))
    out = loop.run(ws, "state")
    assert out["stop_reason"] == "model_gave_up"
    assert out["actions"] == 1


def test_loop_stops_on_budget():
    ws = _ws()
    script = [{"tool_calls": [{"name": "generate", "arguments": {"prompt": f"p{i}"}}]}
              for i in range(10)]
    loop = AgentLoop(ScriptedChat(script), _tools(), LoopPolicy(action_budget=2))
    out = loop.run(ws, "state")
    assert out["stop_reason"] == "budget_exhausted"
    assert out["actions"] == 2


def test_loop_handles_unknown_tool():
    ws = _ws()
    chat = ScriptedChat([{"tool_calls": [{"name": "nope", "arguments": {}}]},
                         {"tool_calls": []}])
    out = AgentLoop(chat, _tools(), LoopPolicy(action_budget=2)).run(ws, "s")
    assert out["stop_reason"] == "model_finished"


def test_loop_records_errors_on_tool_failure():
    def boom(**kw):
        raise RuntimeError("backend down")

    tools = _tools()
    tools["generate"].execute = boom
    ws = _ws()
    chat = ScriptedChat([{"tool_calls": [{"name": "generate", "arguments": {"prompt": "p"}}]},
                         {"tool_calls": []}])
    AgentLoop(chat, tools, LoopPolicy(action_budget=2)).run(ws, "s")
    assert any("backend down" in e for e in ws.errors)


def test_harness_loop_mode_requires_chat(tmp_path):
    from tests.conftest import make_cfg
    try:
        Harness(FakeGenerator(), FakeJudge(), None, None, make_cfg(mode="loop"), str(tmp_path))
    except ValueError:
        return
    raise AssertionError("loop 模式无 chat 应在构造期报错")


def test_harness_loop_mode_runs(tmp_path):
    from tests.conftest import make_cfg
    from tests.fakes import FakeParser

    chat = ScriptedChat([{"tool_calls": [{"name": "generate", "arguments": {"prompt": "p"}}]},
                         {"tool_calls": []}])
    h = Harness(FakeGenerator(), FakeJudge(ok_every=999), FakeParser(), chat,
                make_cfg(mode="loop", budget=4), str(tmp_path))
    ws = h.run("一只猫", "p1")
    assert ws.stop_reason
    traj = json.loads((tmp_path / "trajectories" / "p1.json").read_text(encoding="utf-8"))
    assert traj["mode"] == "loop"
    assert traj["strategy"] == "model"

def test_policy_read_budget_limits_llm_calls():
    from src.agent.loop_policy import LoopPolicy
    from src.core.errors import BudgetExceeded
    p = LoopPolicy(action_budget=8, max_read_calls=2, max_read_repeat=5)
    tools = _tools()
    p.check_tool(tools["inspect"], {"image": "i", "constraint_ids": ["c1"]})
    p.check_tool(tools["inspect"], {"image": "i", "constraint_ids": ["c2"]})
    try:
        p.check_tool(tools["compare"], {"image_a": "a", "image_b": "b"})
    except BudgetExceeded as e:
        assert e.code == "read_budget"
        return
    raise AssertionError


def test_policy_compare_costs_two_reads():
    from src.agent.loop_policy import LoopPolicy
    p = LoopPolicy(action_budget=8, max_read_calls=2, max_read_repeat=5)
    tools = _tools()
    p.check_tool(tools["compare"], {"image_a": "a", "image_b": "b"})
    assert p.read_calls == 2


def test_loop_rejects_fabricated_url():
    tools = _tools()
    ws = _ws()
    chat = ScriptedChat([{"tool_calls": [{"name": "edit", "arguments": {
        "image": "https://example.com/current_image.jpg", "instruction": "x"}}]},
        {"tool_calls": []}])
    out = AgentLoop(chat, tools, LoopPolicy(action_budget=2)).run(ws, "s")
    assert out["actions"] == 0
    assert out["history"][0]["result"]["error"] == "invalid_image"


def test_loop_rejects_give_up_before_trying():
    tools = _tools()
    ws = _ws()
    chat = ScriptedChat([{"tool_calls": [{"name": "give_up", "arguments": {"reason": "懒得改"}}]},
                         {"tool_calls": []}])
    out = AgentLoop(chat, tools, LoopPolicy(action_budget=2)).run(ws, "s")
    assert out["stop_reason"] == "model_finished"
    assert out["history"][0]["result"]["error"] == "give_up_too_early"


def test_loop_retries_retryable_error():
    calls = {"n": 0}

    def flaky(**kw):
        calls["n"] += 1
        if calls["n"] == 1:
            raise ConnectionError("temporary")
        return {"image": "fake://ok"}

    tools = _tools()
    tools["generate"].execute = flaky
    ws = _ws()
    chat = ScriptedChat([{"tool_calls": [{"name": "generate", "arguments": {"prompt": "p"}}]},
                         {"tool_calls": []}])
    import src.agent.loop as loopmod
    loopmod.RETRY_BACKOFF = 0
    out = AgentLoop(chat, tools, LoopPolicy(action_budget=4)).run(ws, "s")
    assert calls["n"] == 2
    assert out["final_image"] == "fake://ok"


def test_loop_no_retry_on_terminal_error():
    calls = {"n": 0}

    def boom(**kw):
        calls["n"] += 1
        raise ValueError("bad request")

    tools = _tools()
    tools["generate"].execute = boom
    ws = _ws()
    chat = ScriptedChat([{"tool_calls": [{"name": "generate", "arguments": {"prompt": "p"}}]},
                         {"tool_calls": []}])
    AgentLoop(chat, tools, LoopPolicy(action_budget=4)).run(ws, "s")
    assert calls["n"] == 1
    assert ws.errors


def test_loop_rollback_changes_current_image():
    ws = _ws()
    ws.rounds = [Round(1, "fake://old", [], {})]
    ws.final_image = "fake://cur"
    tools = build_tools({"gen": FakeGenerator(), "judge": FakeJudge(ok_every=3),
                         "constraints": _cons, "rounds": lambda: ws.rounds})
    chat = ScriptedChat([{"tool_calls": [{"name": "rollback", "arguments": {"round_no": 1}}]},
                         {"tool_calls": []}])
    out = AgentLoop(chat, tools, LoopPolicy(action_budget=2)).run(ws, "s")
    assert out["final_image"] == "fake://old"
    assert "fake://old" in ws.final_image

def test_policy_edit_repeat_limit():
    from src.agent.loop_policy import LoopPolicy
    p = LoopPolicy(action_budget=8, max_edit_same_target=2)
    tools = _tools()
    args = {"image": "i", "instruction": "Change the cat to red"}
    p.check_tool(tools["edit"], args)
    p.check_tool(tools["edit"], args)
    try:
        p.check_tool(tools["edit"], args)
    except HarnessError as e:
        assert e.code == "edit_repeat_exceeded"
        return
    raise AssertionError


def test_policy_stall_blocks_edit():
    from src.agent.loop_policy import LoopPolicy
    p = LoopPolicy(action_budget=8, max_stall_rounds=2, max_edit_same_target=99)
    p.observe(0.5)
    p.observe(0.5)
    p.observe(0.5)
    assert p.stalled
    try:
        p.check_tool(_tools()["edit"], {"image": "i", "instruction": "x"})
    except HarnessError as e:
        assert e.code == "stalled_no_edit"
        return
    raise AssertionError


def test_policy_stall_resets_on_progress():
    from src.agent.loop_policy import LoopPolicy
    p = LoopPolicy(max_stall_rounds=2)
    p.observe(0.3)          # 首次有进步，stall 归零
    p.observe(0.3)
    p.observe(0.3)
    assert p.stalled
    p.observe(0.6)
    assert not p.stalled
    assert p.best_coverage == 0.6


def test_policy_stall_allows_generate():
    from src.agent.loop_policy import LoopPolicy
    p = LoopPolicy(action_budget=8, max_stall_rounds=1)
    p.observe(0.3)
    p.observe(0.3)
    assert p.stalled
    p.check_tool(_tools()["generate"], {"prompt": "x"})


def test_policy_hint_mentions_stall():
    from src.agent.loop_policy import LoopPolicy
    p = LoopPolicy(max_stall_rounds=1)
    p.observe(0.3)
    p.observe(0.3)
    assert "generate" in p.hint()


def test_loop_reports_status_to_model():
    """模型应当能看到执行进度与停滞提示。"""
    seen = []

    class RecChat(ScriptedChat):
        def complete_json(self, system, user):
            seen.append(user)
            return super().complete_json(system, user)

    ws = _ws()
    chat = RecChat([{"tool_calls": [{"name": "generate", "arguments": {"prompt": "p"}}]},
                    {"tool_calls": []}])
    AgentLoop(chat, _tools(), LoopPolicy(action_budget=4)).run(ws, "s")
    assert "当前状态" in seen[0]
    assert "已执行" in seen[0]
