"""循环策略：模型有决策权，但权限、预算、去重、终止、防退化都由这里控制。

核心约束：**初始生成只有 1 次，后续修复必须走 edit**。

原因：如果 agent 靠反复 generate，那它和 B1 best-of-N 就没有本质区别——
都是在独立采样里挑最好的。只有 edit 才是「在已有图上定向改进」，
这才是本方案与 best-of-N 的分界点。

但主体完全缺失时 edit 确实无力，所以留一个逃生舱：连续多次 edit 毫无进展时
允许 1 次额外 generate 换底图。

七层保护：
  ① 图像预算 / 只读 LLM 预算分开计
  ② 同一只读工具同参数不重复
  ③ 模型轮次上限
  ④ 同一编辑指令重复次数上限
  ⑤ 无进展检测 —— 连续 N 轮覆盖率没提升
  ⑥ generate 配额 —— 初始 1 次 + 逃生舱 1 次
  ⑦ 退化保护 —— 覆盖率大幅下降时提示回滚
"""

from dataclasses import dataclass, field

from ..core.errors import BudgetExceeded, HarnessError

MAX_ACTIONS = 8
MAX_MODEL_TURNS = 16
MAX_READ_CALLS = 4
MAX_READ_REPEAT = 1
MAX_EDIT_SAME_INSTRUCTION = 1  # 同一条编辑指令不用第二次
MAX_STALL_ROUNDS = 2
MAX_CONTEXT_CHARS = 12000
REGEN_COVERAGE_DROP = 0.2      # 覆盖率跌破这个比例才算「救不回来」

READ_COST = {"inspect": 1, "compare": 2, "rollback": 0, "give_up": 0}


@dataclass
class LoopPolicy:
    max_actions: int = MAX_ACTIONS
    max_model_turns: int = MAX_MODEL_TURNS
    max_read_calls: int = MAX_READ_CALLS
    max_read_repeat: int = MAX_READ_REPEAT
    max_edit_same_instruction: int = MAX_EDIT_SAME_INSTRUCTION
    max_stall_rounds: int = MAX_STALL_ROUNDS
    max_context_chars: int = MAX_CONTEXT_CHARS

    action_budget: int = 8
    # generate 配额：初始 1 次在外层消耗，这里管后续
    escape_generate: int = 1

    actions: int = 0
    turns: int = 0
    read_calls: int = 0
    used: dict = field(default_factory=dict)
    edit_ledger: dict = field(default_factory=dict)
    generates: int = 0
    stall: int = 0
    best_coverage: float = -1.0
    current_coverage: float = -1.0
    best_image: str = ""
    blocking_count: int = 0

    # ---------------------------------------------------------------- 轮次

    def check_turn(self):
        self.turns += 1
        if self.turns > self.max_model_turns:
            raise BudgetExceeded(f"模型轮次超限（{self.max_model_turns}）", "turn_budget")

    # ------------------------------------------------------------ 进度跟踪

    def observe(self, coverage_ratio, blocking=0):
        ratio = float(coverage_ratio)
        self.current_coverage = ratio
        self.blocking_count = int(blocking)
        if ratio > self.best_coverage + 1e-3:
            self.best_coverage = ratio
            self.stall = 0
        else:
            self.stall += 1

    @property
    def stalled(self):
        return self.stall >= self.max_stall_rounds

    @property
    def degraded(self):
        """当前覆盖率明显低于历史最好。"""
        return (self.best_coverage > 0
                and self.current_coverage >= 0
                and self.current_coverage < self.best_coverage - REGEN_COVERAGE_DROP)

    # ---------------------------------------------------------------- 工具

    def check_tool(self, tool, args):
        name = tool.name
        if tool.costly and self.actions >= self.action_budget:
            raise BudgetExceeded(f"图像执行预算已用完（{self.action_budget}）", "exec_budget")
        if tool.read_only:
            cost = READ_COST.get(name, 1)
            if self.read_calls + cost > self.max_read_calls:
                raise BudgetExceeded(
                    f"只读工具的 LLM 调用已达上限（{self.max_read_calls}）", "read_budget")

    def before_tool(self, name, args):
        """执行前的领域规则，抛 HarnessError 即拒绝。"""
        key = (name, tuple(sorted((k, str(v)) for k, v in args.items())))
        if name in READ_COST and self.used.get(key, 0) >= self.max_read_repeat:
            raise HarnessError(f"重复调用: {name}", "duplicate_call")

        if name == "generate":
            if self.generates >= self.escape_generate:
                raise HarnessError(
                    "generate 配额已用完。修复必须用 edit 在现有图上改，"
                    "不允许推倒重来——那样就和 best-of-N 一样了",
                    "generate_budget")
            if not self.stalled and not self.degraded:
                raise HarnessError(
                    "generate 只在连续多轮编辑无进展时才允许（逃生舱）。"
                    "当前还有进展空间，请用 edit 定向修改",
                    "generate_too_early")

        if name == "edit":
            instr = str(args.get("instruction", ""))
            key = normalize_instruction(instr)
            if self.edit_ledger.get(key, 0) >= self.max_edit_same_instruction:
                raise HarnessError(
                    "这条编辑思路已经试过了（措辞不同但意图相同）。"
                    "换一个完全不同的改法：改别的部位、改别的约束、或先 inspect 看清现状",
                    "edit_repeat")
            if self.stalled:
                raise HarnessError(
                    f"已经连续 {self.stall} 轮没有提升了。如果确认救不回来，"
                    f"可以调用 generate 换一张底图（仅 {self.escape_generate} 次机会）",
                    "stalled_no_edit")

        return True

    def after_tool(self, tool, args):
        name = tool.name
        key = (name, tuple(sorted((k, str(v)) for k, v in args.items())))
        self.used[key] = self.used.get(key, 0) + 1
        if tool.costly:
            self.actions += 1
        if tool.read_only:
            self.read_calls += READ_COST.get(name, 1)
        if name == "generate":
            self.generates += 1
        if name == "edit":
            instr = str(args.get("instruction", ""))
            key = normalize_instruction(instr)
            self.edit_ledger[key] = self.edit_ledger.get(key, 0) + 1

    # ---------------------------------------------------------------- 查询

    @property
    def exhausted(self):
        return self.actions >= self.action_budget

    @property
    def tried_anything(self):
        return self.actions > 0

    def hint(self):
        if self.degraded:
            return (f"当前 {self.current_coverage:.0%}，历史最好 {self.best_coverage:.0%}。"
                    f"这张图比之前差，建议 rollback 回最好那轮再继续 edit。")
        if self.stalled:
            left = self.escape_generate - self.generates
            return (f"已经连续 {self.stall} 轮没提升。"
                    + ("可以考虑 generate 换一张底图。" if left > 0
                       else "generate 名额已用完，请用 edit 换一种修改思路。"))
        if self.actions == self.action_budget - 1:
            return "只剩最后 1 次图像操作，请做最有把握的一步。"
        return ""

    def budget_hint(self):
        """阻塞条数与剩余预算的对比，用来判断这张图修不修得完。"""
        left = self.action_budget - self.actions
        if self.blocking_count <= 0:
            return ""
        if self.blocking_count > left:
            return (f"还有 {self.blocking_count} 条约束没满足，但只剩 {left} 次操作，"
                    f"逐条改来不及；若 generate 还有名额可以换底图。")
        return f"还有 {self.blocking_count} 条没满足，剩 {left} 次操作，够逐条改。"


def normalize_instruction(text):
    """把编辑指令归约成指纹，用于判断「换汤不换药」的重复编辑。

    模型经常只改几个虚词或词形就当成新指令，完整字符串比对挡不住。
    这里：去标点 → 去停用词 → 粗略词干化 → 取前 4 个实词。
    """
    import re
    words = re.findall(r"[a-z]+", (text or "").lower())
    stop = {"the", "a", "an", "and", "so", "that", "it", "is", "to", "of", "with",
            "in", "on", "for", "be", "are", "as", "its", "them", "they", "this",
            "change", "make", "clearly", "should", "has"}
    kept = []
    for w in words:
        if w in stop:
            continue
        # 粗略词干化：去掉复数与常见后缀
        for suf in ("ing", "ed", "es", "s"):
            if len(w) > 4 and w.endswith(suf):
                w = w[: -len(suf)]
                break
        kept.append(w)
    return " ".join(kept[:4])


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
