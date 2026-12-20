"""策略族公共接口：所有决策器实现 choose(ws, verdicts, diagnoses) -> Action。"""

from dataclasses import dataclass

from ...data.constraints import FAMILY_RANK

SEVERITY = {"violated": 0, "uncertain": 1, "satisfied": 2}


@dataclass
class Action:
    kind: str
    constraint_id: str = ""
    instruction: str = ""  # Legacy suggestion only; never an execution command.
    reason: str = ""


class Decider:
    name = "base"

    def choose(self, ws, verdicts, diagnoses=None) -> Action:
        raise NotImplementedError


def choose_repair(decider, ws, vector, diagnoses):
    """Only reliable image defects may become edit targets."""
    from ...verifier.observation import repair_target
    from ...core.errors import HarnessError
    rows = vector.to_dicts()
    actionable = [v for v in rows if v["state"] == "satisfied" or repair_target(v)]
    if any(v["state"] != "satisfied" for v in rows) and not any(repair_target(v) for v in rows):
        raise HarnessError("No reliable image-repair target", "unreliable_target_feedback")
    action = decider.choose(ws, actionable, diagnoses)
    if not isinstance(action, Action):
        raise TypeError(f"Invalid repair action: {action!r}")
    if action.kind == "edit" and action.constraint_id not in {v["constraint_id"] for v in rows if repair_target(v)}:
        raise HarnessError("Unreliable edit target", "unreliable_target_feedback")
    return action


def rank_blocking(verdicts, constraints):
    """阻塞约束排序：严重度 → 家族依赖序 → 存在性优先 → 分数 → id。

    family 优先于 score：主体都不存在时改属性毫无意义，
    哪怕属性分数更低也要先把 count 修好。
    """
    cmap = {c.id: c for c in constraints}
    bad = [v for v in verdicts if v["state"] != "satisfied"]

    def key(v):
        c = cmap.get(v["constraint_id"])
        fam = FAMILY_RANK.get(c.type, len(FAMILY_RANK)) if c is not None else 99
        exists_bonus = -1 if (c is not None and c.is_existence) else 0
        return (SEVERITY.get(v["state"], 9), fam, exists_bonus,
                float(v.get("score", 0.0)), v["constraint_id"])

    return sorted(bad, key=key)
