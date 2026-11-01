"""规则策略：由人预先规定「什么时候编辑、什么时候重来」。

默认动作是 edit —— 图已经在了，在它上面改最省。

只有四种情况才 resample：
  ① 修不完   阻塞条数超过剩余预算，逐个修来不及
  ② 底图太差 覆盖率低于阈值，改动量太大
  ③ 改不动   同一约束编辑多次且分数无提升
  ④ 删实例   数量过多，删除会破坏其它已满足的约束
"""

from ...data.constraints import Type
from .. import instructions
from .base import Action, Decider, rank_blocking

IMPROVE_EPS = 0.05
LOW_COVERAGE = 0.3


class RulePolicy(Decider):
    name = "rule"

    def __init__(self, max_repair=2, min_coverage=LOW_COVERAGE):
        self.max_repair = max_repair
        self.min_coverage = min_coverage

    def choose(self, ws, verdicts, diagnoses=None):
        ranked = rank_blocking(verdicts, ws.constraints)
        if not ranked:
            return Action("accept", reason="全部约束 satisfied")

        reason = self._resample_reason(ws, verdicts, ranked)
        if reason:
            return Action("resample", ranked[0]["constraint_id"], reason=reason)

        cmap = {c.id: c for c in ws.constraints}
        dmap = {d.constraint_id: d for d in (diagnoses or [])}
        target = self._pick_target(ranked, cmap)
        cid = target["constraint_id"]
        return self._edit(cid, cmap.get(cid), dmap.get(cid))

    # ---------------------------------------------------------- 是否重来

    def _resample_reason(self, ws, verdicts, ranked):
        blocking = len(ranked)
        total = len(verdicts)
        budget_left = max(self._budget_left(ws), 0)
        ratio = (total - blocking) / total if total else 0.0

        # ① 修不完：阻塞条数严格超过剩余预算（相等时正好每步修一条，仍可 edit）
        if blocking > budget_left:
            return (f"阻塞 {blocking} 条 > 剩余预算 {budget_left} 次，"
                    f"逐条编辑来不及 → 重采样换底图")
        # ② 底图太差：改动量超出编辑能力。只剩一条待修时不算太差
        if ratio < self.min_coverage and blocking > 1:
            return (f"覆盖率 {ratio:.0%} < {self.min_coverage:.0%}，"
                    f"底图太差，改动量超出编辑能力 → 重采样")
        # ③ 改不动
        stuck = [v["constraint_id"] for v in ranked if self._stuck(ws, v)]
        if stuck:
            return f"{stuck[0]} 已编辑 {self.max_repair} 次无提升 → 重采样"
        # ④ 删实例风险高
        extra = [v["constraint_id"] for v in ranked if self._is_extra_count(ws, v)]
        if extra:
            return f"{extra[0]} 数量过多，删除实例会破坏其它约束 → 重采样"
        return ""

    def _stuck(self, ws, v):
        """同一约束编辑达到上限，且分数相比编辑前没有提升。"""
        cid = v["constraint_id"]
        edits = [r for r in ws.rounds
                 if r.action.get("kind") == "edit" and r.action.get("constraint_id") == cid]
        if len(edits) < self.max_repair:
            return False
        before = [self._score_at(ws, cid, r.round_no - 1) for r in edits if r.round_no > 1]
        base = max(before) if before else 0.0
        return float(v.get("score", 0.0)) <= base + IMPROVE_EPS

    def _is_extra_count(self, ws, v):
        c = next((x for x in ws.constraints if x.id == v["constraint_id"]), None)
        if c is None or c.type is not Type.COUNT:
            return False
        evidence = (v.get("evidence") or "").lower()
        return any(w in evidence for w in ("多了", "额外", "多余", "extra", "too many"))

    @staticmethod
    def _budget_left(ws):
        cap = getattr(ws, "budget", None)
        return (cap if isinstance(cap, int) else 8) - ws.ledger.exec

    # ---------------------------------------------------------- 选哪个改

    @staticmethod
    def _pick_target(ranked, cmap):
        """优先挑依赖已满足的：物体都不存在时先别改它的属性。"""
        for v in ranked:
            c = cmap.get(v["constraint_id"])
            if c is None or c.type is Type.COUNT:
                return v
        return ranked[0]

    def _edit(self, cid, c, d):
        failure = d.failure_type if d else ""
        instruction = instructions.build(c, failure)
        if d is not None and d.source == "llm" and d.edit_instruction:
            instruction = f"{d.edit_instruction} {instructions.PRESERVE_TAIL}"
        why = failure or (c.type.value if c is not None else "unknown")
        return Action("edit", cid, instruction, reason=f"{cid} 诊断为 {why} → 定向编辑")

    @staticmethod
    def _score_at(ws, cid, round_no):
        for r in ws.rounds:
            if r.round_no == round_no:
                for v in r.verdicts:
                    if v["constraint_id"] == cid:
                        return float(v.get("score", 0.0))
        return 0.0
