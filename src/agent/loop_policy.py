"""循环策略：给模型资源，让它自己决定怎么花。

唯一硬预算：**图像执行次数**（与 B1 的 N 严格对齐）。
其余都是软提示，模型自己权衡检查几次、改几次。

保留的硬规则只有防止失控的那几条：
  ① 图像执行次数上限——实验契约，不能破
  ② 同一查询不重复——重复同样的 inspect 没有信息增益
  ③ 编辑思路语义去重——换汤不换药的编辑不会有不同结果
  ④ generate 配额——初始 1 次 + 逃生舱 1 次，逼它在图上改
  ⑤ 连续无新图则提示，不硬停
"""

from dataclasses import dataclass, field

from ..core.errors import BudgetExceeded, HarnessError

MAX_EDIT_SAME_INSTRUCTION = 1
MAX_STALL_ROUNDS = 2
MAX_IDLE_TURNS = 6          # 连续这么多轮没产生新图就收尾，防死循环
MAX_CONTEXT_CHARS = 12000
REGEN_COVERAGE_DROP = 0.2

READ_COST = {"inspect": 1, "compare": 2, "rollback": 0, "give_up": 0}


@dataclass
class LoopPolicy:
    """预算由 action_budget 决定，其余参数只影响提示与防呆。"""

    action_budget: int = 8
    escape_generate: int = 1
    escape_generate_stuck: int = 2     # 诊断判定不可局部修复时放宽到这个数
    max_edit_same_instruction: int = MAX_EDIT_SAME_INSTRUCTION
    max_stall_rounds: int = MAX_STALL_ROUNDS
    max_idle_turns: int = MAX_IDLE_TURNS
    max_context_chars: int = MAX_CONTEXT_CHARS
    max_model_turns: int = 12
    turns: int = 0
    executor: object = None

    @property
    def remaining_actions(self):
        return (self.executor.remaining if self.executor is not None
                else max(self.action_budget - self.actions, 0))

    actions: int = 0
    read_calls: int = 0
    idle_turns: int = 0
    used: dict = field(default_factory=dict)
    edit_ledger: dict = field(default_factory=dict)
    generates: int = 0
    stall: int = 0
    best_coverage: float = -1.0
    current_coverage: float = -1.0
    best_image: str = ""
    blocking_count: int = 0
    unlocalizable: int = 0
    max_target_strategy_failures: int = 2
    max_branch_roots: int = 3
    target_routes: dict = field(default_factory=dict)
    invalid_candidates: int = 0
    max_invalid_candidates: int = 2

    def record_target(self, args, info):
        from copy import deepcopy
        from ..verifier.observation import target_evidence, evidence_dominates
        cid = args.get("constraint_id")
        if not cid:
            return
        route = self.target_routes.setdefault(cid, {"failures": {}, "cumulative_failures": {}, "attempts": [],
                                                     "branch_roots": [], "last_output": None, "frontier": [], "seen": []})
        parent, strategy = args.get("image"), args.get("strategy", "pose")
        if (not route["attempts"] or parent != route["last_output"]) and parent not in route["branch_roots"]:
            route["branch_roots"].append(parent)
        before = target_evidence(info.get("before_target"))
        after = target_evidence(info.get("target_verdict")) if info.get("verified") else None
        def remember(value):
            if not value:
                return
            if value not in route["seen"]:
                route["seen"].append(deepcopy(value))
            if not any(old == value or evidence_dominates(old, value) for old in route["frontier"]):
                route["frontier"] = [old for old in route["frontier"] if not evidence_dominates(value, old)]
                route["frontier"].append(deepcopy(value))
        for historical in info.get("historical_targets", []):
            remember(target_evidence(historical))
        remember(before)
        delta = info.get("target_progress", {})
        parent_gain = bool(before and after and evidence_dominates(after, before))
        preserved = not info.get("regressed") and not delta.get("lost_checks") and not delta.get("regressed")
        was_seen = after is not None and after in route["seen"]
        breakthrough = bool(parent_gain and preserved and not was_seen and route["frontier"] and
                            all(evidence_dominates(after, old) for old in route["frontier"]))
        if breakthrough:
            route["failures"][strategy] = 0
            outcome = "historical_breakthrough"
        else:
            route["failures"][strategy] = route["failures"].get(strategy, 0) + 1
            route["cumulative_failures"][strategy] = route["cumulative_failures"].get(strategy, 0) + 1
            outcome = ("unverified_or_uncomparable" if not after or not before else
                       "regression" if not preserved else "historical_recovery" if was_seen and parent_gain
                       else "no_new_best")
        if preserved:
            remember(after)
        route["last_output"] = info.get("image")
        route["last_outcome"] = outcome
        route["attempts"].append({"parent": parent, "image": info.get("image"), "strategy": strategy,
                                  "details": dict(args.get("details") or {}), "observed_gain": breakthrough,
                                  "parent_gain": parent_gain, "outcome": outcome,
                                  "before_evidence": before, "after_evidence": after,
                                  "target_progress": deepcopy(delta), "regressed": list(info.get("regressed", []))})

    def route_options(self):
        return {cid: {"strategy_failures": dict(r["failures"]),
                      "cumulative_failures": dict(r["cumulative_failures"]),
                      "branch_roots": list(r["branch_roots"]), "last_outcome": r.get("last_outcome"),
                      "historical_frontier": r["frontier"],
                      "available_strategies": [s for s in ("pose", "layout", "emphasize")
                                               if r["failures"].get(s, 0) < self.max_target_strategy_failures],
                      "attempts": len(r["attempts"])} for cid, r in self.target_routes.items()}

    def check_turn(self):
        if self.turns >= self.max_model_turns:
            raise BudgetExceeded("模型决策轮数已达上限", "turn_budget")
        self.turns += 1
        if self.idle_turns >= self.max_idle_turns:
            raise BudgetExceeded(
                f"连续 {self.idle_turns} 轮没有产生新图", "no_progress")

    def note_idle(self):
        self.idle_turns += 1

    def note_progress(self):
        self.idle_turns = 0

    # ------------------------------------------------------------ 进度跟踪

    def observe(self, coverage_ratio, blocking=0, unlocalizable=0, allow_stall_reset=True):
        ratio = float(coverage_ratio)
        self.current_coverage = ratio
        self.blocking_count = int(blocking)
        self.unlocalizable = int(unlocalizable)
        if ratio > self.best_coverage + 1e-3:
            self.best_coverage = ratio
            self.stall = 0 if allow_stall_reset else self.stall + 1
        else:
            self.stall += 1

    @property
    def stalled(self):
        return self.stall >= self.max_stall_rounds

    def reset_branch(self, coverage=None, image=""):
        """A fresh base starts a new branch: old stall, failures and branch best must not judge it."""
        self.stall = 0
        for route in self.target_routes.values():
            route["failures"] = {}
        if coverage is not None:
            self.current_coverage = float(coverage)
            self.best_coverage = float(coverage)
        if image:
            self.best_image = image

    @property
    def degraded(self):
        return (self.best_coverage > 0
                and self.current_coverage >= 0
                and self.current_coverage < self.best_coverage - REGEN_COVERAGE_DROP)

    # ---------------------------------------------------------------- 硬约束

    def check_tool(self, tool, args):
        """唯一的硬预算：图像执行次数。只读查询不设上限，只记账。"""
        if tool.costly and self.remaining_actions <= 0:
            raise BudgetExceeded(f"图像执行预算已用完（{self.action_budget}）", "exec_budget")

    def before_tool(self, name, args):
        """领域规则，抛 HarnessError 即拒绝。"""
        key = (name, tuple(sorted((k, str(v)) for k, v in args.items())))
        if name in READ_COST and self.used.get(key, 0) >= 1:
            raise HarnessError("同样的查询已经做过，重复查不会有新信息", "duplicate_call")

        if name == "generate":
            if self.generates >= self.generate_quota():
                raise HarnessError(
                    "generate 配额已用完。修复必须用 edit 在现有图上改，"
                    "推倒重来就等于放弃已经满足的约束", "generate_budget")
            if not (self.stalled or self.degraded or self.unlocalizable):
                raise HarnessError(
                    "generate 只在两种情况下允许：连续多轮编辑无进展，"
                    "或诊断判定问题不可局部修复。当前还有改进空间，请用 edit",
                    "generate_too_early")

        if name == "edit":
            route = self.target_routes.get(args.get("constraint_id"), {})
            strategy = args.get("strategy", "pose")
            if route.get("failures", {}).get(strategy, 0) >= self.max_target_strategy_failures:
                raise HarnessError("该目标的同策略连续未观测到收益；换策略、其他目标或停止", "target_stalled")
            parent = args.get("image")
            roots = route.get("branch_roots", [])
            if (len(roots) >= self.max_branch_roots and parent not in roots
                    and parent != route.get("last_output")):
                raise HarnessError("该目标的分支起点已达上限，请复用已有路线或停止", "branch_limit")
            if self.edit_ledger.get(edit_key(args), 0) >= self.max_edit_same_instruction:
                raise HarnessError(
                    "这条编辑思路已经试过了。换一个完全不同的改法："
                    "改别的部位、改别的约束、或先 inspect 看清现状", "edit_repeat")
        return True

    def after_tool(self, tool, args):
        name = tool.name
        key = (name, tuple(sorted((k, str(v)) for k, v in args.items())))
        self.used[key] = self.used.get(key, 0) + 1
        # 图像尝试在 _execute 发出前计数，失败重试同样计入。
        if tool.read_only:
            self.read_calls += READ_COST.get(name, 1)
        if name == "generate":
            self.generates += 1
        if name == "edit":
            k = edit_key(args)
            self.edit_ledger[k] = self.edit_ledger.get(k, 0) + 1

    # ---------------------------------------------------------------- 查询

    def generate_quota(self):
        """诊断说改不动时允许多换一次底图，否则只有初始那一次额度。"""
        return (self.escape_generate_stuck if self.unlocalizable
                else self.escape_generate)

    @property
    def exhausted(self):
        return self.remaining_actions <= 0

    @property
    def tried_anything(self):
        return self.actions > 0

    def budget_hint(self):
        left = self.remaining_actions
        if self.blocking_count <= 0:
            return f"还剩 {left} 次图像操作。"
        if self.blocking_count > left:
            return (f"还有 {self.blocking_count} 条约束没满足，但只剩 {left} 次图像操作，"
                    f"逐条改来不及；若 generate 还有名额可以考虑换底图。")
        return f"还有 {self.blocking_count} 条没满足，剩 {left} 次图像操作，够逐条改。"

    def hint(self):
        if self.degraded:
            return (f"当前 {self.current_coverage:.0%}，历史最好 {self.best_coverage:.0%}。"
                    f"这张图比之前差，建议 rollback 回最好那轮再继续 edit。")
        if self.stalled:
            left = self.generate_quota() - self.generates
            return (f"已经连续 {self.stall} 轮没提升。"
                    + ("可以考虑 generate 换一张底图。" if left > 0
                       else "generate 名额已用完，请用 edit 换一种修改思路。"))
        if self.unlocalizable:
            left = self.generate_quota() - self.generates
            return (f"有 {self.unlocalizable} 条阻塞项被诊断判定为不可局部修复"
                    + ("，建议用 generate 换一张底图。" if left > 0
                       else "，但 generate 配额已用完。"))
        if self.idle_turns >= 2:
            return f"已连续 {self.idle_turns} 轮没有产生新图，图像预算还没用完。"
        return ""


# 改什么动作：用来把「modify the pose」和「recolour the fur」区分开
def edit_key(args):
    if args.get("constraint_id"):
        import json
        plan = dict(args.get("plan") or {})
        if isinstance(plan.get("scope"), dict):
            plan["scope"] = {**plan["scope"], "instance_ids": sorted(plan["scope"].get("instance_ids", []))}
        return "|".join(str(args.get(k, "pose" if k == "strategy" else ""))
                        for k in ("image", "constraint_id", "strategy")) + "|" + json.dumps(
                            {"details": args.get("details", {}), "plan": plan, "edit_mode": args.get("edit_mode", "auto")}, sort_keys=True)
    return normalize_instruction(str(args.get("instruction", "")))


_INTENT_WORDS = {
    "pose": "pose", "poses": "pose", "posture": "pose", "facing": "pose",
    "face": "pose", "limb": "pose", "limbs": "pose", "paw": "pose", "paws": "pose",
    "recolor": "color", "colour": "color", "color": "color", "paint": "color",
    "repaint": "color", "tone": "color", "shade": "color",
    "pattern": "pattern", "stripe": "pattern", "stripes": "pattern",
    "checkered": "pattern", "spotted": "pattern",
    "material": "material", "surface": "material", "texture": "material",
    "make": "material", "read": "material",
    "move": "position", "place": "position", "position": "position",
    "above": "position", "below": "position", "left": "position",
    "right": "position", "front": "position", "behind": "position",
    "add": "count", "remove": "count", "more": "count",
    "background": "background", "scene": "background",
}


def normalize_instruction(text):
    """把编辑指令归约成「改了哪类东西 + 涉及哪些对象」的指纹。

    只取前几个实词不够用：模型会把
      "Change the pose of the six raccoons and two koalas"
      "Change the pose of all six raccoons"
      "Change the pose of the six stone raccoons"
    当成三条不同指令反复提交，而它们改的是同一件事。
    这里抽出改动意图与对象，让这三条撞同一个指纹。
    """
    import re
    low = (text or "").lower()
    words = re.findall(r"[a-z]+", low)

    intents = sorted({_INTENT_WORDS[w] for w in words if w in _INTENT_WORDS})
    # 对象：复数名词（去掉形容词与数量词）
    skip = {"the", "a", "an", "and", "so", "that", "it", "is", "to", "of", "with",
            "in", "on", "for", "be", "are", "as", "its", "them", "they", "this",
            "change", "make", "clearly", "should", "has", "all", "both", "each",
            "every", "six", "two", "three", "four", "five", "one", "seven", "eight"}
    objs = []
    for w in words:
        if w in skip or w in _INTENT_WORDS or len(w) < 3:
            continue
        for suf in ("es", "s"):
            if len(w) > 4 and w.endswith(suf):
                w = w[: -len(suf)]
                break
        if w not in objs:
            objs.append(w)
    if not intents and not objs:
        return " ".join(words[:4])
    return "|".join(intents) + "::" + ",".join(sorted(objs)[:4])


def clamp_context(messages, limit):
    import json
    while len(json.dumps(messages, ensure_ascii=False, default=str)) > limit and len(messages) > 4:
        for m in messages:
            if m.get("role") == "tool" and not m.get("_trimmed"):
                m["content"] = '{"truncated":true}'
                m["_trimmed"] = True
                break
        else:
            break
    return messages
