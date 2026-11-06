"""③ 修复决策模块。

提案原文：routes strategies based on diagnosis results and performs targeted
editing for local errors and global resampling for overall deviations.

模块本身只负责「拿到诊断 → 产出动作」，具体策略由 strategy/ 提供，
这样规则策略、随机策略、LLM 策略可以互换（消融）。
"""

from ..strategy.base import Action
from ...verifier.observation import repair_target
from ...core.errors import HarnessError


class RepairModule:
    name = "repair"

    def __init__(self, decider):
        self.decider = decider

    @property
    def strategy(self):
        return getattr(self.decider, "name", type(self.decider).__name__)

    def run(self, ws, vector, diagnoses):
        rows = vector.to_dicts()
        actionable = [v for v in rows if v["state"] == "satisfied" or repair_target(v)]
        if any(v["state"] != "satisfied" for v in rows) and not any(repair_target(v) for v in rows):
            raise HarnessError("No reliable image-repair target", "unreliable_target_feedback")
        action = self.decider.choose(ws, actionable, diagnoses)
        if not isinstance(action, Action):
            raise TypeError(f"策略 {self.strategy} 返回了非法动作: {action!r}")
        if action.kind == "edit" and action.constraint_id not in {v["constraint_id"] for v in rows if repair_target(v)}:
            raise HarnessError("Unreliable edit target", "unreliable_target_feedback")
        return action
