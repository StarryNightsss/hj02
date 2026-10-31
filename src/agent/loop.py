"""模型驱动的主循环。

对应 xiangkou 的 AgentLoop：模型提出工具调用 → 策略层授权与计费 → Harness 执行
→ 结果投影回模型 → 模型继续决策，直到模型不再调用工具或预算耗尽。

与规则策略的区别：谁决定下一步动作。这里由模型决定，规则策略作为消融。

四条兜底：
  ① 可重试错误自动重试一次，不打扰模型
  ② 图片 URL 必须在已知集合里，拒绝模型编造
  ③ 一次图像都没修过时，不允许 give_up
  ④ 模型决策本身失败时降级为结束，不炸整条轨迹
"""

import json
import time

from ..core.errors import BudgetExceeded, HarnessError, classify
from ..skills.registry import registry
from .loop_policy import LoopPolicy, clamp_context

MAX_TOOL_RETRY = 1
RETRY_BACKOFF = 1.5


def build_system_prompt():
    """system prompt = 导演技能 + 工具说明书。"""
    reg = registry()
    parts = []
    for group, name in (("agent", "director"), ("agent", "tool-guide")):
        try:
            parts.append(reg.get(group, name).body)
        except FileNotFoundError:
            continue
    return "\n\n".join(parts)


def tool_declarations(tools):
    return [t.declaration() for t in tools.values()]


IMAGE_ARG_KEYS = ("image", "image_a", "image_b")


def _status_text(policy, ws=None):
    """每轮附带的状态摘要：模型必须看到自己已经试过什么、还剩多少预算。"""
    tried = "、".join(f"{k[:40]}×{v}" for k, v in policy.edit_ledger.items()) or "还没有"
    return (f"进度：已执行 {policy.actions}/{policy.action_budget} 次图像操作，"
            f"最优覆盖率 {max(policy.best_coverage, 0):.0%}，"
            f"连续停滞 {policy.stall} 轮。已用过的编辑指令：{tried}。")


class AgentLoop:
    def __init__(self, chat, tools, policy=None, on_verdict=None):
        self.chat = chat
        self.tools = tools
        self.policy = policy or LoopPolicy(action_budget=8)
        self.on_verdict = on_verdict      # 回调：产出新图后返回覆盖率，用于进度跟踪

    # ------------------------------------------------------------------

    def run(self, ws, state_text):
        """返回 {actions, stop_reason, history, final_image}。"""
        policy = self.policy
        messages = [{"role": "user", "content": state_text}]
        history = []
        current_image = ws.final_image
        known_images = {current_image} if current_image else set()
        stop_reason = "model_finished"

        while True:
            try:
                policy.check_turn()
            except BudgetExceeded as e:
                stop_reason = e.code
                break

            clamp_context(messages, policy.max_context_chars)
            step = self._ask_model(messages)
            if step is None:
                stop_reason = "model_error"
                break

            calls = step.get("tool_calls") or []
            if not calls:
                stop_reason = "model_finished"
                if step.get("thinking"):
                    history.append({"type": "note", "content": step["thinking"]})
                break

            for call in calls:
                name = call.get("name", "")
                args = call.get("arguments") or {}
                tool = self.tools.get(name)
                if tool is None:
                    messages.append(_tool_msg({"error": f"未知工具 {name}"}))
                    continue

                # ② URL 白名单
                bad = _unknown_image(args, known_images)
                if bad:
                    messages.append(_tool_msg({
                        "error": f"图片地址无效: {bad}",
                        "hint": f"必须使用这些已存在的图片之一：{sorted(known_images)}",
                        "code": "invalid_image"}))
                    history.append({"tool": name, "arguments": args,
                                    "result": {"error": "invalid_image"}})
                    continue

                # ③ 禁止零尝试放弃
                if name == "give_up" and not policy.tried_anything:
                    messages.append(_tool_msg({
                        "error": "还没有尝试修复过任何一次",
                        "hint": "预算还没用，先用 edit 或 generate 尝试至少一次再决定是否放弃",
                        "code": "give_up_too_early"}))
                    history.append({"tool": name, "arguments": args,
                                    "result": {"error": "give_up_too_early"}})
                    continue

                try:
                    policy.check_tool(tool, args)
                except HarnessError as e:
                    messages.append(_tool_msg({"error": str(e), "code": e.code}))
                    history.append({"tool": name, "arguments": args,
                                    "result": {"rejected": e.code}})
                    continue
                except BudgetExceeded as e:
                    stop_reason = e.code
                    messages.append(_tool_msg({"error": str(e), "code": e.code}))
                    history.append({"tool": name, "arguments": args,
                                    "result": {"rejected": e.code}})
                    return _out(policy, stop_reason, history, current_image)

                result, err = self._execute(tool, args, ws)
                history.append({"tool": name, "arguments": args, "result": result})
                if err:
                    messages.append(_tool_msg({"error": str(err), "code": err.code}))
                    continue

                if isinstance(result, dict) and result.get("image"):
                    current_image = result["image"]
                    known_images.add(current_image)
                    ws.final_image = current_image
                    if self.on_verdict:
                        try:
                            policy.observe(self.on_verdict(current_image, name, args))
                        except Exception:
                            pass
                payload = _project(name, result)
                if policy.hint():
                    payload["提示"] = policy.hint()
                messages.append(_tool_msg(payload))

                if isinstance(result, dict) and result.get("stop"):
                    return _out(policy, "model_gave_up", history, current_image)
                # rollback 恢复出来的图要重新加进白名单，否则后续 edit/inspect 会被拒
                if isinstance(result, dict) and result.get("rollback_to") is not None:
                    restored = result.get("image")
                    if restored:
                        current_image = restored
                        known_images.add(restored)
                        ws.final_image = restored
                if policy.exhausted:
                    return _out(policy, "budget_exhausted", history, current_image)

        return _out(policy, stop_reason, history, current_image)

    # ------------------------------------------------------------------

    def _execute(self, tool, args, ws):
        """① 可重试错误自动重试，返回 (result, error)。"""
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

    def _ask_model(self, messages):
        recent = messages[-6:]
        payload = {
            "可用工具": tool_declarations(self.tools),
            "当前状态": _status_text(self.policy, None),
            "最近交互": recent,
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


def _out(policy, stop_reason, history, current_image):
    return {"actions": policy.actions, "stop_reason": stop_reason,
            "history": history, "final_image": current_image}


def _tool_msg(payload):
    return {"role": "tool", "content": json.dumps(payload, ensure_ascii=False)}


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
