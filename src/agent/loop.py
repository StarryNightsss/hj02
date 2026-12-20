"""模型驱动的主循环。

只给模型两类硬资源：图像执行次数（与 B1 的 N 对齐）、以及不可违反的几条防呆规则。
其余——查几次、改几次、要不要回退——全部由模型自己权衡。

兜底：
  ① 可重试错误自动重试一次
  ② 图片 URL 必须在已知集合里
  ③ 一次图像都没修过时不允许 give_up
  ④ 被拒时回传具体替代做法；连续被拒过多则终止
"""

import json
import hashlib
import time
from dataclasses import dataclass, field

from ..core.errors import BudgetExceeded, HarnessError, classify
from ..core.execution import ImageExecutor
from ..core.retry import retry_call
from ..skills.registry import registry
from ..verifier.observation import target_change, repair_target, repair_feedback
from .loop_policy import LoopPolicy, clamp_context

MAX_TOOL_RETRY = 1
RETRY_BACKOFF = 1.5
MAX_CONSECUTIVE_REJECTS = 8
RECOVERABLE_STOPS = frozenset({"repeated_rejection", "model_gave_up"})
IMAGE_ARG_KEYS = ("image", "image_a", "image_b")

REJECT_HINT = {
    "generate_too_early": "现在不该重来。用 edit 在当前图上改——说清改哪个部位、改成什么具体值。",
    "generate_budget": "重来机会用完了。必须用 edit，换个角度改。",
    "stalled_no_edit": "连续没提升。换一种改法，或 rollback 回最好那轮。",
    "edit_repeat": "这条思路用过了。换一种说法：指明具体部位和目标值，或者去修另一条约束。",
    "duplicate_call": "同样的查询做过了。直接根据已知信息动手。",
    "invalid_image": "图片地址不对。必须用状态里的「当前图url」。",
    "give_up_too_early": "一次都没修就想放弃。先做一次 edit。",
    "target_stalled": "该目标重复策略未观测到收益。查看路线状态，选择未试策略或不同目标；必要时停止。",
    "branch_limit": "分支已达上限，复用已有父图或停止，不要继续扩展候选。",
    "local_region_unavailable": "当前计划无法安全限定区域；选择其他目标或停止。不要猜测新坐标。",
    "local_geometry_changed": "局部结果改变了裁剪比例，已拒绝且消耗一次图像请求。保留父图，换目标或停止。",
    "local_context_changed": "局部结果改变了受保护的上下文，已拒绝。保留父图，换目标或停止。",
    "local_no_change": "局部结果没有像素改动，不能算作修复。换目标或停止。",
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
    """每轮附带的状态摘要：剩余预算、进度、可用回滚轮次。"""
    tried = "、".join(f"{k[:34]}×{v}" for k, v in policy.edit_ledger.items()) or "还没有"
    rounds = ""
    if ws is not None and ws.rounds:
        rounds = "可回滚的轮次：" + "、".join(str(r.round_no) for r in ws.rounds) + "。"
    return (f"当前覆盖率 {max(policy.current_coverage, 0):.0%}，"
            f"历史最好 {max(policy.best_coverage, 0):.0%}；"
            f"图像预算 {policy.actions}/{policy.action_budget}"
            f"（generate {policy.generates}/{policy.escape_generate}）。"
            f"{policy.budget_hint()}{rounds}"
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
    rejected_requests: set = field(default_factory=set)
    turn_valid: bool = False

    def accept_image(self, image):
        self.current_image = image
        self.known_images.add(image)


_EDIT_PLAN_KEYS = ("operation", "target_role", "reference_role", "scope")


def _normalize_edit_args(name, args):
    """Tolerate the two observed layer confusions without relaxing plan validation.

    Models sometimes put plan fields at the top level, or put details inside plan.
    Only these documented/observed shape errors are moved; every value is still
    validated by the tool schema and validate_edit_plan afterwards.
    """
    if name != "edit" or not isinstance(args, dict):
        return args, []
    args = dict(args)
    moved = []
    if args.get("plan") in (None, {}, ""):
        nested = {key: args.pop(key) for key in _EDIT_PLAN_KEYS if key in args}
        if nested:
            args["plan"] = nested
            moved.extend(nested)
    if isinstance(args.get("plan"), dict) and "details" in args["plan"]:
        plan = dict(args["plan"])
        details = plan.pop("details")
        args["plan"] = plan
        if isinstance(details, dict) and details and "details" not in args:
            args["details"] = details
        moved.append("details")
    return args, moved


class AgentLoop:
    def __init__(self, chat, tools, policy=None, on_verdict=None):
        self.chat = chat
        self.tools = tools
        self.policy = policy or LoopPolicy(action_budget=8)
        self.on_verdict = on_verdict

    def run(self, ws, state_text):
        """返回 {actions, stop_reason, history, final_image}。"""
        self.workspace = ws
        attached = [t.image_executor for t in self.tools.values() if t.image_executor is not None]
        executor = self.policy.executor or (attached[0] if attached else None)
        self.policy.executor = executor or ImageExecutor(None, ws.ledger,
                                                         ws.ledger.exec + self.policy.action_budget)
        if self.policy.executor.ledger is not ws.ledger:
            raise HarnessError("循环与图像执行器账本不一致", "ledger_mismatch")
        if any(e is not self.policy.executor for e in attached):
            raise HarnessError("工具图像执行器不一致", "executor_mismatch")
        self._initial_exec = ws.ledger.exec
        st = LoopState(self.policy, history=ws.tool_history,
                       messages=[{"role": "user", "content": state_text}],
                       current_image=ws.final_image)
        if ws.final_image:
            st.known_images.add(ws.final_image)

        while True:
            if self.policy.exhausted:
                return _out(st, "budget_exhausted")
            try:
                self.policy.check_turn()
            except BudgetExceeded as e:
                return _out(st, e.code)

            clamp_context(st.messages, self.policy.max_context_chars)
            step = self._ask_model(st.messages, ws)
            if step is None:
                return _out(st, "model_error")
            st.history.append({"type": "decision", "turn": self.policy.turns, "output": step})
            ws.ledger.record("decision", turn=self.policy.turns, output=step)

            calls = step.get("tool_calls") or []
            stop = None
            if not isinstance(calls, list):
                ws.ledger.record("tool_rejected", reason="tool_calls_not_array", arguments=calls)
                if self._count_reject(st):
                    stop = "too_many_rejects"
            elif not calls:
                if step.get("thinking"):
                    st.history.append({"type": "note", "content": step["thinking"]})
                stop = "model_finished"
            else:
                for call in calls:
                    if not isinstance(call, dict) or not isinstance(call.get("arguments", {}), dict):
                        ws.ledger.record("tool_rejected", reason="invalid_call_shape", arguments=call)
                        st.messages.append(_tool_msg({"error": "Invalid tool call shape"}))
                        if self._count_reject(st):
                            stop = "too_many_rejects"
                            break
                        continue
                    verdict = self._call_tool(st, ws, call.get("name", ""),
                                              call.get("arguments") or {})
                    if verdict:
                        stop = verdict
                        break
            if not st.turn_valid:
                self.policy.turns = max(0, self.policy.turns - 1)
            st.turn_valid = False
            if stop is None:
                continue
            if stop in RECOVERABLE_STOPS and self._try_recover(st, ws):
                if ws.accepted:
                    return _out(st, "accepted")
                continue
            return _out(st, stop)

    # ------------------------------------------------------------ 单次调用

    def _call_tool(self, st, ws, name, args):
        """执行一次工具调用。返回终止原因字符串表示应结束，None 表示继续。"""
        tool = self.tools.get(name) if isinstance(name, str) else None
        if tool is None:
            st.messages.append(_tool_msg({"error": f"未知工具 {name}"}))
            item = {"tool": name, "arguments": args, "result": {"error": "unknown_tool"}}
            st.history.append(item)
            ws.ledger.record("tool_rejected", reason="unknown_tool", **item)
            return self._count_reject(st)

        args, normalized = _normalize_edit_args(name, args)
        if normalized:
            ws.ledger.record("tool_args_normalized", tool=name, normalized=normalized)
        reject = self._precheck(st, name, args)
        if reject:
            stop = self._remember_rejection(st, ws, name, args, reject)
            st.messages.append(_tool_msg(reject))
            st.history.append({"tool": name, "arguments": args,
                               "result": {"error": reject["code"]}})
            ws.ledger.record("tool_rejected", tool=name, arguments=args, reason=reject["code"])
            counted = self._count_reject(st)
            return stop or counted

        st.turn_valid = True
        source_image = args.get("image", st.current_image)
        result, err = self._execute(tool, args, ws)
        st.history.append({"tool": name, "arguments": args, "result": result,
                           "error": err.to_dict() if err else None})
        ws.ledger.record("tool_finished", tool=name, arguments=args, result=result,
                         error=err.to_dict() if err else None)
        if err:
            if tool.costly:
                ws.record_transition(source_image, {"kind": name, **args}, error=str(err))
            st.messages.append(_tool_msg(_reject_payload(err.code, str(err))))
            return self._count_reject(st)

        st.rejects = 0
        self.policy.after_tool(tool, args)
        if isinstance(result, dict):
            self._absorb(st, ws, name, args, result)
            if ws.stop_reason == "observation_invalid":
                return ws.stop_reason
            if ws.accepted:
                return "accepted"
            if result.get("stop"):
                return "model_gave_up"
        if self.policy.exhausted:
            return "budget_exhausted"
        return None

    def _remember_rejection(self, st, ws, name, args, reject):
        """One correction opportunity per unchanged rejected request/evidence."""
        source = next((r for r in reversed(ws.rounds)
                       if r.verified and r.image == args.get("image", st.current_image)), None)
        evidence = source.verdicts if source else ws.current_feedback.get("verdicts", [])
        snapshot = {"name": name, "args": args, "reason": reject["code"],
                    "evidence": evidence, "actions": self.policy.actions,
                    "generates": self.policy.generates}
        fingerprint = hashlib.sha256(json.dumps(snapshot, sort_keys=True, default=str).encode()).hexdigest()
        repeated = fingerprint in st.rejected_requests
        st.rejected_requests.add(fingerprint)
        reject.update(repair_feedback(evidence))
        tips = [t for t in (self.policy.budget_hint(), self.policy.hint()) if t]
        if tips:
            reject["提示"] = " ".join(tips)
        next_step = ("Use another repairable target or correct arguments; unchanged rejected requests stop on repetition. "
                     "Report errors cannot be fixed by editing pixels.")
        if reject.get("code") == "invalid_edit_plan":
            next_step = self._invalid_plan_next_step(ws, args)
        reject["next_step"] = next_step
        reason = "repeated_rejection" if repeated else None
        if reject["code"] == "unreliable_target_feedback" and evidence and not reject["repairable"]:
            reason = "no_repair_targets"
        ws.ledger.record("rejection_route", reason=reject["code"], repeated=repeated,
                         repairable=reject["repairable"], stop_reason=reason)
        return reason

    def _invalid_plan_next_step(self, ws, args):
        """After a malformed plan, point at untried legal strategies or the generate escape."""
        from .plans import legal_strategies
        target = next((c for c in ws.constraints if c.id == args.get("constraint_id")), None)
        if target is None:
            return "The plan is invalid for this target; correct the operation/strategy and retry once."
        legal = legal_strategies(target)
        failures = (self.policy.target_routes.get(target.id) or {}).get("failures", {})
        tried = {s for s, n in failures.items() if n >= 1}
        untried = sorted(legal - tried)
        if untried:
            return (f"Invalid strategy for this operation; untried legal strategies: {untried}. "
                    "Use one of them or switch target; unchanged rejected requests stop on repetition.")
        left = self.policy.generate_quota() - self.policy.generates
        if left > 0:
            return ("No untried legal edit strategy remains for this target. "
                    f"generate is still available ({left} left); use it to get a new base image, or give_up.")
        return "No untried legal edit strategy remains and generate is exhausted; give_up with the best image."

    def _try_recover(self, st, ws):
        """Before a stuck exit, spend one image attempt on a fresh base if a route remains."""
        if self.policy.remaining_actions <= 0 or self.policy.blocking_count <= 0:
            return False
        if self.policy.generate_quota() - self.policy.generates <= 0:
            return False
        tool = self.tools.get("generate")
        if tool is None:
            return False
        args = {"prompt": ws.prompt}
        result, err = self._execute(tool, args, ws)
        if err or not isinstance(result, dict) or not result.get("image"):
            return False
        self.policy.after_tool(tool, args)
        image = result["image"]
        info = self.on_verdict(image, "generate", args) if self.on_verdict else {"verified": True}
        if self.on_verdict and not info.get("verified"):
            ws.ledger.record("stuck_recovery_failed", image=image, error=info.get("error", ""))
            return False
        st.accept_image(image)
        st.rejects = 0
        if self.on_verdict:
            ws.current_feedback = info
            self.policy.observe(info["coverage"], len(info["blocking"]), info["unlocalizable"])
            self.policy.reset_branch(info["coverage"], image)
        ws.ledger.record("stuck_recovery", image=image, remaining=self.policy.remaining_actions)
        st.messages.append(_tool_msg({"image": image, "current_image": image,
                                      "recovered": "fresh_base_image",
                                      "feedback": ws.current_feedback}))
        return True

    def _precheck(self, st, name, args):
        """执行前的检查，返回拒绝载荷或 None。"""
        bad = _unknown_image(args, st.known_images)
        if bad:
            payload = _reject_payload("invalid_image", f"图片地址无效: {bad}")
            payload["可用图片"] = sorted(st.known_images)
            return payload
        if name == "give_up" and not self.policy.tried_anything:
            return _reject_payload("give_up_too_early", "还没有尝试修复过任何一次")
        try:
            self.tools[name].validate(args)
            if name == "edit":
                from ..editing.routing import requested_route
                requested_route(getattr(self, "edit_config_mode", "off"), args.get("edit_mode", "auto"))
                target = next((c for c in self.workspace.constraints
                               if c.id == args.get("constraint_id")), None)
                if target is None:
                    return _reject_payload("invalid_constraint", "目标约束不存在")
                feedback = self.workspace.current_feedback
                if self.workspace.rounds:
                    source = next((r for r in reversed(self.workspace.rounds)
                                   if r.verified and r.image == args.get("image")), None)
                    if source is None:
                        return _reject_payload("unverified_parent", "只能从已有完整判定的父图编辑")
                    source_target = next((v for v in source.verdicts if v["constraint_id"] == target.id), None)
                    if source_target is None or (not repair_target(source_target) and source_target["state"] != "satisfied"):
                        return _reject_payload("unreliable_target_feedback", "反馈存在协议或事实冲突，不能靠编辑图片修复输出格式")
                    if any(v["constraint_id"] == target.id and v["state"] == "satisfied"
                           for v in source.verdicts):
                        return _reject_payload("invalid_constraint", "该约束在指定父图中已满足")
                if (feedback.get("verified") and feedback.get("image") == args.get("image")
                        and args["constraint_id"] not in feedback["blocking"]):
                    return _reject_payload("invalid_constraint", "目标已满足，只能修复阻塞项")
                if args.get("plan") is not None:
                    from .plans import validate_edit_plan, default_strategy
                    parent = next((r for r in reversed(self.workspace.rounds) if r.verified and r.image == args.get("image")), None)
                    observed = next((v for v in parent.verdicts if v["constraint_id"] == target.id), None) if parent else None
                    validate_edit_plan(args["plan"], target, parent, observed, args.get("strategy") or default_strategy(target, args["plan"]))
            self.policy.check_tool(self.tools[name], args)
            self.policy.before_tool(name, args)
        except BudgetExceeded as e:
            return _reject_payload(e.code, str(e))
        except HarnessError as e:
            return {**_reject_payload(e.code, str(e)), **getattr(e, "details", {})}
        return None

    def _count_reject(self, st):
        """连续被拒太多说明模型卡住了，收尾而不是空转烧轮次。"""
        st.rejects += 1
        return "too_many_rejects" if st.rejects >= MAX_CONSECUTIVE_REJECTS else None

    def _absorb(self, st, ws, name, args, result):
        """把工具结果并入状态：新图登记、进度跟踪、退化回滚、结果回传模型。

        只读工具（inspect/compare/rollback）本来就不产新图，
        不能算作「没有进展」——那会让 no_progress 在正常工作时误触发。
        只有产生图像的工具才好判定进展。
        """
        image = result.get("image")
        restored = result.get("rollback_to") is not None and image
        if image:
            st.accept_image(image)
            ws.final_image = image
        if image and not restored:
            self.policy.note_progress()
            executed_args = {**args}
            for key in ("executed_instruction", "executed_prompt", "validated_plan", "plan_adjustments", "plan_source", "local_edit"):
                if key in result:
                    executed_args[key] = result[key]
            self._track_progress(st, ws, name, executed_args, image)
        elif restored and self.on_verdict:
            self._restore(st, ws, image, name)
        elif self.tools[name].costly:
            self.policy.note_idle()
        payload = dict(result)
        payload["current_image"] = st.current_image
        payload["feedback"] = ws.current_feedback
        tips = [t for t in (self.policy.budget_hint(), self.policy.hint()) if t]
        if tips:
            payload["提示"] = " ".join(tips)
        st.messages.append(_tool_msg(payload))

    def _track_progress(self, st, ws, name, args, image):
        source_image = args.get("image", ws.current_feedback.get("image", ""))
        from copy import deepcopy
        source = next((r for r in reversed(ws.rounds) if r.image == source_image and r.verified), None)
        before = deepcopy(source.verdicts) if source else []
        cid = args.get("constraint_id")
        historical_targets = [deepcopy(v) for r in ws.rounds if r.verified for v in r.verdicts
                              if v["constraint_id"] == cid]
        if not self.on_verdict:
            ws.record_transition(source_image, {"kind": name, **args}, image)
            return
        try:
            info = self.on_verdict(image, name, args)
        except Exception as e:
            ws.errors.append(str(classify(e, stage="verdict")))
            info = {"verified": False, "error": str(e)}
        ws.record_transition(source_image, {"kind": name, **args}, image,
                             info.get("verdicts") if info.get("verified") else None,
                             info.get("error", ""), before=before)
        route_info = {**info,
                      "before_target": next((v for v in before if v["constraint_id"] == cid), None),
                      "target_verdict": next((v for v in info.get("verdicts", []) if v["constraint_id"] == cid), None),
                      "historical_targets": historical_targets}
        if info.get("observation_invalid"):
            if name == "edit":
                self.policy.record_target(args, {**route_info, "verified": False})
            ws.ledger.record("observation_protocol_failed", image=image)
            ws.accepted = False
            if self.policy.best_image:
                self._restore(st, ws, self.policy.best_image, "restore_invalid_observation")
                self.policy.invalid_candidates += 1
                if (self.policy.invalid_candidates < self.policy.max_invalid_candidates
                        and self.policy.remaining_actions > 0
                        and self.policy.turns < self.policy.max_model_turns
                        and ws.current_feedback.get("repairable")):
                    ws.ledger.record("candidate_recovered", rejected_image=image,
                                     parent=ws.final_image, remaining=self.policy.remaining_actions)
                    return
            ws.stop_reason = "observation_invalid"
            return
        if not info.get("verified"):
            if name == "edit":
                self.policy.record_target(args, {**route_info, "image": image})
            ws.errors.append("verify_failed: " + info.get("error", "unknown"))
            ws.accepted = False
            best = self.policy.best_image
            if best:
                self._restore(st, ws, best, "restore_unverified")
            return
        cov = info["coverage"]
        evidence_gain = any(target_change(next((old for old in before if old["constraint_id"] == v["constraint_id"]), None), v).get("improved")
                            for v in info.get("verdicts", [])) and not info.get("regressed")
        if name == "edit":
            self.policy.record_target(args, route_info)
            evidence_gain = self.policy.target_routes[cid]["attempts"][-1]["observed_gain"]
            ws.ledger.record("target_route_updated", constraint_id=args.get("constraint_id"),
                             routes=self.policy.route_options())
        self.policy.observe(cov, len(info["blocking"]), info["unlocalizable"], allow_stall_reset=bool(evidence_gain))
        if info["accepted"]:
            ws.accepted = True
            return
        best = ws.best_round()
        if best:
            self.policy.best_image = best.image
        if (self.policy.degraded or info.get("regressed") or info.get("target_progress", {}).get("regressed")
                or info.get("target_progress", {}).get("lost_checks")) and self.policy.best_image:
            best = self.policy.best_image
            ws.errors.append("auto_rollback: 约束或目标子条件退化，恢复统一排序的最佳候选")
            self._restore(st, ws, best, "auto_rollback")
        elif best is None and cov >= self.policy.best_coverage - 1e-9:
            self.policy.best_image = image
        ws.ledger.record("candidate_selection", selection=ws.selection_notes)

    def _restore(self, st, ws, image, reason):
        info = self.on_verdict(image, reason, {})
        if not info.get("verified") or info.get("image") != image:
            raise HarnessError("恢复图片没有匹配的已验证判定", "restore_failed")
        st.accept_image(image)
        ws.final_image = image
        ws.current_feedback = info
        ws.accepted = info["accepted"]
        self.policy.current_coverage = info["coverage"]
        self.policy.blocking_count = len(info["blocking"])
        self.policy.unlocalizable = info["unlocalizable"]
        ws.ledger.record("image_restored", image=image, reason=reason, feedback=info)

    def _execute(self, tool, args, ws):
        """可重试错误自动重试，返回 (result, error)。"""
        attempt = 0
        def request():
            nonlocal attempt
            attempt += 1
            started = time.perf_counter()
            ws.ledger.record("tool_attempt_started", tool=tool.name, attempt=attempt,
                             arguments=args, remaining=self.policy.remaining_actions)
            try:
                if tool.costly:
                    self.policy.check_tool(tool, args)
                    if tool.image_executor is None:
                        result = self.policy.executor.call(tool.name, lambda: tool.run(**args),
                                                           arguments=args)
                    else:
                        result = tool.run(**args)
                else:
                    result = tool.run(**args)
                ws.ledger.record("tool_attempt_succeeded", tool=tool.name, attempt=attempt,
                                 duration_ms=round((time.perf_counter() - started) * 1000, 3))
                return result
            except Exception as e:
                err = classify(e, tool.name)
                ws.ledger.record("tool_attempt_failed", tool=tool.name, attempt=attempt,
                                 duration_ms=round((time.perf_counter() - started) * 1000, 3),
                                 error=err.to_dict(), remaining=self.policy.remaining_actions)
                raise
            finally:
                # 仅展示派生值，预算权限以共享执行器/账本为准。
                self.policy.actions = ws.ledger.exec - self._initial_exec

        try:
            return retry_call(request, stage=tool.name, attempts=MAX_TOOL_RETRY + 1, delay=RETRY_BACKOFF), None
        except Exception as exc:
            error = classify(exc, tool.name)
            ws.errors.append(str(error))
            return None, error

    def _ask_model(self, messages, ws=None):
        from .plans import plan_contract
        from ..editing.routing import route_hint
        payload = {
            "可用工具": tool_declarations(self.tools),
            "当前状态": _status_text(self.policy, ws),
            "最近交互": messages[-6:],
            "固定任务": {"prompt": ws.prompt,
                         "constraints": [c.to_dict() for c in ws.constraints]} if ws else {},
            "最新完整反馈": ws.current_feedback if ws else {},
            "当前图片": ws.final_image if ws else "",
            "目标路线": self.policy.route_options(),
            "允许计划": [plan_contract(c) for c in ws.constraints] if ws else [],
            "编辑路线": [route_hint(c, getattr(self, "edit_config_mode", "off"))
                       for c in ws.constraints] if ws else [],
            "可用分支父图": ([{"round_no": r.round_no, "image": r.image,
                              "blocking": r.blocking} for r in ws.rounds if r.verified]
                            if ws else []),
            "实际配额": {"generate": self.policy.generate_quota(),
                         "remaining_image_attempts": self.policy.remaining_actions,
                         "max_model_turns": self.policy.max_model_turns},
            "提醒": ("输出 JSON：{\"thinking\":\"...\",\"tool_calls\":[{\"name\":\"...\","
                     "\"arguments\":{...}}]}。不需要再修就返回空 tool_calls 数组。"),
        }
        try:
            system, user = build_system_prompt(), json.dumps(payload, ensure_ascii=False)
            def attempt(number):
                if ws is not None:
                    ws.ledger.record("decision_request_attempt", attempt=number)
            out = retry_call(lambda: self.chat.complete_json(system, user),
                             stage="model_decision", attempts=2, on_attempt=attempt)
        except Exception as e:
            if ws is not None:
                ws.errors.append(str(classify(e, stage="model_decision")))
                ws.ledger.record("decision_failed", error=classify(e, "model_decision").to_dict())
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
