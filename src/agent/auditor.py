"""受限的存疑复核（Limited Uncertainty Override）。

只有同时满足三个条件才允许翻转 uncertain：
  ① 剩余阻塞项全部是 uncertain（没有 violated）
  ② 这些项已连续 blocking_rounds 轮卡住
  ③ 都属于可复核类别，且独立 auditor 认为全部满足

数量、方向性关系、排除类不允许被覆盖——这些必须有明确结论。
"""

import json
from dataclasses import dataclass

from ..skills.registry import registry
from ..verifier.state import State, Verdict

AUDITOR_SKILL = ("verify", "auditor")

# 允许复核的约束类型 / 关系
OVERRIDE_TYPES = {"attribute"}
OVERRIDE_RELATIONS = {"inside", "on"}
OVERRIDE_ATTRS = {"color", "material", "pattern", "shape", "pose", "state"}

MIN_ROUNDS = 2

AUDIT_SYS_TAIL = """

## 本次需要复核的检查

{checks}

请只看这些检查，判断是否全部满足。拿不准就判不通过。
只输出 JSON：{{"all_checks_passed": false, "short_reason": "", "check_reasoning": ""}}
"""


@dataclass
class AuditResult:
    passed: bool
    reason: str = ""
    flipped: list = None

    def __post_init__(self):
        if self.flipped is None:
            self.flipped = []


def overridable(c):
    """该约束是否属于可复核类别。"""
    if c is None:
        return False
    if c.type.value in OVERRIDE_TYPES:
        return not c.attr_kind or c.attr_kind in OVERRIDE_ATTRS
    if c.type.value == "spatial":
        return c.relation in OVERRIDE_RELATIONS
    return False


def persistent_uncertain(ws, vector, rounds=MIN_ROUNDS):
    """返回连续 rounds 轮都卡在 uncertain 的条目；有任何 violated 则不成立。"""
    blocking = vector.blocking()
    if not blocking:
        return []
    if any(v.state is State.VIO for v in blocking):
        return []
    if len(ws.rounds) < rounds:
        return []
    ids = [v.constraint_id for v in blocking]
    for r in ws.rounds[-rounds:]:
        m = {v["constraint_id"]: v["state"] for v in r.verdicts}
        if any(m.get(i) != State.UNC.value for i in ids):
            return []
    return blocking


def build_prompt(constraints, checks):
    skill = registry().get(*AUDITOR_SKILL)
    lines = []
    for c in constraints:
        if c.id in {v.constraint_id for v in checks}:
            lines.append(f"- [{c.id}] {c.text}（主体：{c.subject or '未指定'}，"
                         f"参数：{json.dumps(c.params, ensure_ascii=False)}）")
    return skill.body + AUDIT_SYS_TAIL.format(checks="\n".join(lines))


class UncertaintyAuditor:
    def __init__(self, chat, min_rounds=MIN_ROUNDS):
        self.chat = chat
        self.min_rounds = min_rounds

    def audit(self, ws, image, constraints, vector):
        """尝试复核。返回 AuditResult；不满足条件时 passed=False 且 flipped 为空。"""
        checks = persistent_uncertain(ws, vector, self.min_rounds)
        if not checks:
            return AuditResult(False, "无持续 uncertain")
        cmap = {c.id: c for c in constraints}
        if not all(overridable(cmap.get(v.constraint_id)) for v in checks):
            return AuditResult(False, "存在不可复核的约束类别")
        if self.chat is None:
            return AuditResult(False, "无 chat，无法复核")

        try:
            out = self.chat.vision_json(build_prompt(constraints, checks), image)
        except Exception as e:
            return AuditResult(False, f"复核失败: {type(e).__name__}")

        ok = bool(isinstance(out, dict) and out.get("all_checks_passed"))
        reason = (out or {}).get("short_reason", "") if isinstance(out, dict) else ""
        return AuditResult(ok, reason, [v.constraint_id for v in checks] if ok else [])


def apply_override(vector, flipped):
    """把被复核通过的 uncertain 翻成 satisfied，并给一个保守分数。"""
    if not flipped:
        return vector
    ids = set(flipped)
    entries = []
    for v in vector:
        if (v.constraint_id in ids and v.state is State.UNC and not v.issues
                and v.observation.get("protocol") not in {"grounded-v1", "grounded-v2"}):
            entries.append(Verdict(v.constraint_id, State.SAT,
                                   v.evidence + "（复核通过）", max(v.score, 0.6), v.region,
                                   v.observation, v.observation_status, list(v.issues)))
        else:
            entries.append(v)
    return type(vector)(entries)
