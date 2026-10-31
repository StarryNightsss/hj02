"""循环策略：模型有决策权，但权限、预算、去重、终止、防退化都由这里控制。

对应 xiangkou 的 LoopPolicy：通用循环 + 可插拔钩子，领域约束不进循环本身。

五层保护：
  ① 图像预算 / 只读 LLM 预算分开计
  ② 同一只读工具同参数不重复
  ③ 模型轮次上限
  ④ 同一约束的 edit 次数上限 —— 超过就拒绝，逼模型换 generate
  ⑤ 无进展检测 —— 连续 N 轮覆盖率没提升就拒绝继续 edit
"""

from dataclasses import dataclass, field

from ..core.errors import BudgetExceeded, HarnessError

MAX_ACTIONS = 8          # 一轮对话里最多几次图像执行
MAX_MODEL_TURNS = 16     # 最多几轮「模型想 → 工具跑」
MAX_READ_CALLS = 4       # 只读工具的 LLM 调用总上限
MAX_READ_REPEAT = 1      # 同一只读工具同参数最多次数
MAX_EDIT_SAME_TARGET = 2 # 同一目标约束最多 edit 几次
MAX_STALL_ROUNDS = 2     # 连续几轮覆盖率没提升就算停滞
MAX_CONTEXT_CHARS = 12000

READ_COST = {"inspect": 1, "compare": 2, "rollback": 0, "give_up": 0}


@dataclass
class LoopPolicy:
    max_actions: int = MAX_ACTIONS
    max_model_turns: int = MAX_MODEL_TURNS
    max_read_calls: int = MAX_READ_CALLS
    max_read_repeat: int = MAX_READ_REPEAT
    max_edit_same_target: int = MAX_EDIT_SAME_TARGET
    max_stall_rounds: int = MAX_STALL_ROUNDS
    max_context_chars: int = MAX_CONTEXT_CHARS
    allow_names: set = field(default_factory=set)
    action_budget: int = 8

    actions: int = 0
    turns: int = 0
    read_calls: int = 0
    used: dict = field(default_factory=dict)
    edit_ledger: dict = field(default_factory=dict)   # 约束 id -> edit 次数
    stall: int = 0
    best_coverage: float = -1.0

    # ---------------------------------------------------------------- 轮次

    def check_turn(self):
        self.turns += 1
        if self.turns > self.max_model_turns:
            raise BudgetExceeded(f"模型轮次超限（{self.max_model_turns}）", "turn_budget")

    # ------------------------------------------------------------ 进度跟踪

    def observe(self, coverage_ratio):
        """每轮判定后调用：更新最优覆盖率与停滞计数。"""
        ratio = float(coverage_ratio)
        if ratio > self.best_coverage + 1e-3:
            self.best_coverage = ratio
            self.stall = 0
        else:
            self.stall += 1

    @property
    def stalled(self):
        return self.stall >= self.max_stall_rounds

    # ---------------------------------------------------------------- 工具

    def check_tool(self, tool, args):
        name = tool.name
        if self.allow_names and name not in self.allow_names:
            raise HarnessError(f"工具未授权: {name}", "not_allowed")

        key = (name, tuple(sorted((k, str(v)) for k, v in args.items())))
        if tool.read_only and self.used.get(key, 0) >= self.max_read_repeat:
            raise HarnessError(f"重复调用: {name}", "duplicate_call")

        # ④ 同一目标的 edit 次数上限
        if name == "edit" and self.stalled:
            raise HarnessError(
                f"已连续 {self.stall} 轮没有提升，不能再 edit", "stalled_no_edit")
        target = str(args.get("instruction", ""))
        if name == "edit":
            hits = self.edit_ledger.get(target, 0)
            if hits >= self.max_edit_same_target:
                raise HarnessError(
                    f"这条编辑指令已经用过 {hits} 次了，换一条或改用 generate",
                    "edit_repeat_exceeded")

        if tool.costly:
            if self.actions >= self.action_budget:
                raise BudgetExceeded(f"图像执行预算已用完（{self.action_budget}）", "exec_budget")
            self.actions += 1
        else:
            cost = READ_COST.get(name, 1)
            if self.read_calls + cost > self.max_read_calls:
                raise BudgetExceeded(
                    f"只读工具的 LLM 调用已达上限（{self.max_read_calls}）", "read_budget")
            self.read_calls += cost

        self.used[key] = self.used.get(key, 0) + 1
        if name == "edit":
            self.edit_ledger[target] = self.edit_ledger.get(target, 0) + 1
        return self.actions

    # ---------------------------------------------------------------- 查询

    @property
    def exhausted(self):
        return self.actions >= self.action_budget

    @property
    def tried_anything(self):
        return self.actions > 0

    def hint(self):
        """给模型的软提示：当前状态建议做什么。"""
        if self.stalled:
            return (f"已经连续 {self.stall} 轮没有提升，继续 edit 效果不好。"
                    f"建议改用 generate 换一张图，或者 give_up 结束。")
        if self.actions >= self.action_budget - 1:
            return "图像预算快用完了，请优先做最有把握的那一步。"
        return ""


def clamp_context(messages, limit):
    """超长时把最早的工具结果裁成占位，保留最近的内容。"""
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
