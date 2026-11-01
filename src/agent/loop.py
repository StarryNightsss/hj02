"""模型驱动的主循环。

模型提出工具调用 → 策略层授权与计费 → 执行 → 结果投影回模型 → 模型继续决策，
直到模型不再调用工具或预算耗尽。

四条兜底：
  ① 可重试错误自动重试一次，不打扰模型
  ② 图片 URL 必须在已知集合里，拒绝模型编造
  ③ 一次图像都没修过时，不允许 give_up
  ④ 模型决策本身失败时降级为结束，不炸整条轨迹
"""

import json
import time
from dataclasses import dataclass, field

from ..core.errors import BudgetExceeded, HarnessError, classify
from ..skills.registry import registry
from .loop_policy import LoopPolicy, clamp_context

MAX_TOOL_RETRY = 1
RETRY_BACKOFF = 1.5
MAX_CONSECUTIVE_REJECTS = 4
IMAGE_ARG_KEYS = ("image", "image_a", "image_b")

REJECT_HINT = {
    "generate_too_early": "现在不该重来。用 edit 在当前图上改——说清改哪个部位、改成什么具体值。",
    "generate_budget": "重来机会用完了。必须用 edit，换个角度改。",
    "stalled_no_edit": "连续没提升。换个完全不同的改法，或用 generate 换底图，或 rollback 回最好那轮。",
    "edit_repeat": "这条思路用过了。换一种说法：指明具体部位和目标值，或者先去修另一条约束。",
    "duplicate_call": "同样的查询做过了。用不同参数再查，或直接动手。",
    "invalid_image": "图片地址不对。必须用状态里的「当前图url」。",
    "give_up_too_early": "一次都没修就想放弃。先做一次 edit。",
    "read_budget": "检查次数用完了。别再 inspect，直接根据已知信息动手。",
}


def build_system_prompt():
    """system prompt = 导演技能 + 工具说明书 + 拒绝处置指南。"""
    reg = registry()
    parts = []
    for name in ("director", "tool-guide", "reject-guide"):
        try:
            parts.append(reg.get("agent", name).body)
        except FileNotFoundError:
            continue
    return "\n\n".join(parts)


def tool_declarations(tools):
    return [t.declaration() for t in tools.values()]


def _status_text(policy, ws=None):
    """每轮附带的状态摘要：进度、预算、可用回滚轮次。"""
    tried = "、".join(f"{k[:34]}×{v}" for k, v in policy.edit_ledger.items()) or "还没有"
    rounds = ""
    if ws is not None and ws.rounds:
        rounds = "可回滚的轮次：" + "、".join(str(r.round_no) for r in ws.rounds) + "。"
    return (f"当前覆盖率 {max(policy.current_coverage, 0):.0%}，"
            f"历史最好 {max(policy.best_coverage, 0):.0%}；"
            f"已用 {policy.actions}/{policy.action_budget} 次图像操作"
            f"（generate {policy.generates}/{policy.escape_generate}，其余必须用 edit）。"
            f"连续停滞 {policy.stall} 轮。{rounds}{policy.budget_hint()}"
            f"已用过的编辑思路：{tried}。")


@dataclass
class LoopState:
    """一次 episode 的循环内状态。"""
    policy: LoopPolicy
    history: list = field(default_factory=list)
    messages: list = field(default_factory=list)
    known_images: set = field(default_factory=set)
    current_image: str = ""
    rejects: int = 0

    def accept_image(self, image):
        self.current_image = image
        self.known_images.add(image)


class AgentLoop:
    def __init__(self, chat, tools, policy=None, on_verdict=None):
        self.chat = chat
        self.tools = tools
        self.policy = policy or LoopPolicy(action_budget=8)
        self.on_verdict = on_verdict      # 回调：产出新图后返回 (覆盖率, 阻塞数)

    def run(self, ws, state_text):
        """返回 {actions, stop_reason, history, final_image}。"""
        st = LoopState(self.policy, messages=[{"role": "user", "content": state_text}],
                       current_image=ws.final_image)
        if ws.final_image:
            st.known_images.add(ws.final_image)
        stop_reason = "model_finished"

        while True:
            try:
                self.policy.check_turn()
            except BudgetExceeded as e:
                return _out(st, e.code)

            clamp_context(st.messages, self.policy.max_context_chars)
            step = self._ask_model(st.messages, ws)
            if step is None:
                return _out(st, "model_error")

            calls = step.get("tool_calls") or []
            if not calls:
                if step.get("thinking"):
                    st.history.append({"type": "note", "content": step["thinking"]})
                return _out(st, stop_reason)

            for call in calls:
                verdict = self._call_tool(st, ws, call.get("name", ""),
                                          call.get("arguments") or {})
                if verdict:
                    return _out(st, verdict)

    # ------------------------------------------------------------ 单次调用

    def _call_tool(self, st, ws, name, args):
        """执行一次工具调用。返回终止原因字符串表示应结束，None 表示继续。"""
        tool = self.tools.get(name)
        if tool is None:
            st.messages.append(_tool_msg({"error": f"未知工具 {name}"}))
            return None

        reject = self._precheck(st, name, args)
        if reject:
            st.messages.append(_tool_msg(reject))
            st.history.append({"tool": name, "arguments": args,
                               "result": {"error": reject["code"]}})
            return self._count_reject(st, reject["code"])
        result, err = self._execute(tool, args, ws)
        st.history.append({"tool": name, "arguments": args, "result": result})
        if err:
            st.messages.append(_tool_msg(_reject_payload(err.code, str(err))))
            return self._count_reject(st, err.code)

        st.rejects = 0
        self.policy.after_tool(tool, args)
        if isinstance(result, dict):
            self._absorb(st, ws, name, args, result)
            if result.get("stop"):
                return "model_gave_up"
        if self.policy.exhausted:
            return "budget_exhausted"
        return None

    def _precheck(self, st, name, args):
        """执行前的四项检查，返回拒绝载荷或 None。"""
        bad = _unknown_image(args, st.known_images)
        if bad:
            payload = _reject_payload("invalid_image", f"图片地址无效: {bad}")
            payload["可用图片"] = sorted(st.known_images)
            return payload
        if name == "give_up" and not self.policy.tried_anything:
            return _reject_payload("give_up_too_early", "还没有尝试修复过任何一次")
        tool = self.tools[name]
        try:
            self.policy.check_tool(tool, args)
            self.policy.before_tool(name, args)
        except (HarnessError, BudgetExceeded) as e:
            return _reject_payload(e.code, str(e))
        return None

    def _count_reject(self, st, code):
        """累计连续拒绝次数；预算类拒绝直接终止，其余攒够就终止。"""
        if code in ("exec_budget", "read_budget"):
            return code
        st.rejects += 1
        return "too_many_rejects" if st.rejects >= MAX_CONSECUTIVE_REJECTS else None

    def _absorb(self, st, ws, name, args, result):
        """把工具结果并入状态：新图登记、进度跟踪、退化回滚、结果回传模型。"""
        image = result.get("image")
        restored = result.get("rollback_to") is not None and image
        if image:
            st.accept_image(image)
            ws.final_image = image
        if image and not restored:
            self._track_progress(st, ws, name, args, image)
        payload = _project(name, result)
        tips = [t for t in (self.policy.budget_hint(), self.policy.hint()) if t]
        if tips:
            payload["提示"] = " ".join(tips)
        st.messages.append(_tool_msg(payload))

    def _track_progress(self, st, ws, name, args, image):
        if not self.on_verdict:
            return
        try:
            cov, blocking = self.on_verdict(image, name, args)
        except Exception:
            return
        self.policy.observe(cov, blocking)
        if self.policy.degraded and self.policy.best_image:
            best = self.policy.best_image
            st.accept_image(best)
            ws.final_image = best
            ws.errors.append(f"auto_rollback: 覆盖率 {cov:.0%} 低于最好 "
                             f"{self.policy.best_coverage:.0%}，已回滚")
            self.on_verdict(best, "auto_rollback", {})
        elif cov >= self.policy.best_coverage - 1e-9:
            self.policy.best_image = image

    def _execute(self, tool, args, ws):
        """可重试错误自动重试，返回 (result, error)。"""
        attempt = 0
        while True:
            try:
                return tool.run(**args), None
            except Exception as e:
                err = classify(e, tool.name)
                if err.retryable and attempt < MAX_TOOL_RETRY:
                    attempt += 1
                    time.sleep(RETRY_BACKOFF)
                    continue
                ws.errors.append(str(err))
                return None, err

    def _ask_model(self, messages, ws=None):
        payload = {
            "可用工具": tool_declarations(self.tools),
            "当前状态": _status_text(self.policy, ws),
            "最近交互": messages[-6:],
            "提醒": ("输出 JSON：{\"thinking\":\"...\",\"tool_calls\":[{\"name\":\"...\","
                     "\"arguments\":{...}}]}。不需要再修就返回空 tool_calls 数组。"),
        }
        try:
            out = self.chat.complete_json(
                build_system_prompt(), json.dumps(payload, ensure_ascii=False))
        except Exception:
            return None
        if not isinstance(out, dict):
            return None
        if not out.get("tool_calls") and out.get("name"):
            out["tool_calls"] = [{"name": out["name"], "arguments": out.get("arguments") or {}}]
        return out


def _out(st, stop_reason):
    return {"actions": st.policy.actions, "stop_reason": stop_reason,
            "history": st.history, "final_image": st.current_image}


def _tool_msg(payload):
    return {"role": "tool", "content": json.dumps(payload, ensure_ascii=False)}


def _reject_payload(code, message):
    return {"error": message, "code": code,
            "怎么改": REJECT_HINT.get(code, "换一种做法，不要重复同样的调用。")}


def _unknown_image(args, known):
    """检查所有图片参数是否都在已知集合里。"""
    for key in IMAGE_ARG_KEYS:
        val = args.get(key)
        if isinstance(val, str) and val and val not in known:
            return val
    return ""


def _project(name, result):
    """投影给模型看的字段：只保留决策需要的部分。"""
    if not isinstance(result, dict):
        return result
    if name == "inspect":
        return {"verdicts": [
            {k: v for k, v in item.items() if k in ("constraint_id", "state", "score")}
            for item in (result.get("verdicts") or [])
        ]}
    if name == "compare":
        return {k: result.get(k) for k in ("a", "b", "better")}
    return result
