"""依赖感知的规则策略：与提案的「修复决策模块」对应，是主路径。"""

from ...data.constraints import Type
from .. import instructions
from .base import Action, Decider, rank_blocking

IMPROVE_EPS = 0.05


class RulePolicy(Decider):
    name = "rule"

    def __init__(self, max_repair=2):
        self.max_repair = max_repair

    def choose(self, ws, verdicts, diagnoses=None):
        ranked = rank_blocking(verdicts, ws.constraints)
        if not ranked:
            return Action("accept", reason="全部约束 satisfied")

        cmap = {c.id: c for c in ws.constraints}
        dmap = {d.constraint_id: d for d in (diagnoses or [])}

        for v in ranked:
            cid = v["constraint_id"]
            decision = self._decide_one(ws, v, cmap.get(cid), dmap.get(cid), verdicts)
            if decision is not None:
                return decision
        return Action("resample", ranked[0]["constraint_id"],
                      reason="所有阻塞约束都被历史规则排除 → 重采样")

    # ------------------------------------------------------------------

    def _decide_one(self, ws, v, c, d, verdicts):
        cid = v["constraint_id"]
        score = float(v.get("score", 0.0))
        failure = d.failure_type if d else ""

        # ① 历史升级：编辑多次且无改善 → 全局重采样
        edits = [r for r in ws.rounds
                 if r.action.get("kind") == "edit" and r.action.get("constraint_id") == cid]
        if edits:
            best_before = max(self._score_at(ws, cid, r.round_no) for r in edits)
            if len(edits) >= self.max_repair and score <= best_before + IMPROVE_EPS:
                return Action("resample", cid, reason=(
                    f"{cid} 已 edit {len(edits)} 次且分数未提升"
                    f"（{best_before:.2f}→{score:.2f}）→ 升级重采样"))

        # ② 重复保护：上一轮刚对该约束重采样且无改善 → 换目标
        if self._just_resampled_without_gain(ws, cid, score):
            return None

        # ③ 不可局部修 → 重采样
        if d is not None and not d.localizable:
            return Action("resample", cid,
                          reason=f"{cid} 诊断为 {d.failure_type}，不可局部修复 → 重采样")

        # ④ 依赖检查：主体还没确认存在时，不修改它的属性/关系/动作
        if c is not None and c.type is not Type.COUNT:
            missing = self._missing_subject(verdicts, ws.constraints, c)
            if missing:
                return Action("resample", cid, reason=(
                    f"{cid} 依赖的物体 {missing} 尚未确认存在 → 先解决存在性"))

        # ⑤ 空间关系：布局级问题，默认重采样
        if c is not None and c.type is Type.SPATIAL:
            return Action("resample", cid, reason=(
                f"{cid} 是空间关系失败（{failure or '布局'}）→ 布局级重采样"))

        # ⑥ 数量：多了删不了；物体完全不可见也修不了
        if c is not None and c.type is Type.COUNT:
            if failure == "wrong_count":
                return Action("resample", cid, reason=f"{cid} 数量过多，删除实例风险高 → 重采样")
            if not self._subject_visible(verdicts, ws.constraints, c):
                return Action("resample", cid,
                              reason=f"{cid} 对应物体完全不可见 → 重采样搜索布局")

        # ⑦ 局部可修 → 定向编辑
        instruction = instructions.build(c, failure)
        if d is not None and d.source == "llm" and d.edit_instruction:
            instruction = f"{d.edit_instruction} {instructions.PRESERVE_TAIL}"
        why = failure or (c.type.value if c is not None else "unknown")
        return Action("edit", cid, instruction,
                      reason=f"诊断为 {why}，可局部修复 → 定向编辑")

    # ------------------------------------------------------------------

    @staticmethod
    def _score_at(ws, cid, round_no):
        for r in ws.rounds:
            if r.round_no == round_no:
                for v in r.verdicts:
                    if v["constraint_id"] == cid:
                        return float(v.get("score", 0.0))
        return 0.0

    @classmethod
    def _just_resampled_without_gain(cls, ws, cid, score):
        if len(ws.rounds) < 2:
            return False
        last = ws.rounds[-1]
        if last.action.get("kind") != "resample" or last.action.get("constraint_id") != cid:
            return False
        prev = ws.rounds[-2]
        return cls._score_at(ws, cid, prev.round_no) - score <= IMPROVE_EPS

    @staticmethod
    def _exists_verdicts(verdicts, constraints, subject):
        ids = [c.id for c in constraints if c.subject == subject and c.is_existence]
        return [v for v in verdicts if v["constraint_id"] in ids]

    @classmethod
    def _subject_visible(cls, verdicts, constraints, c):
        ex = cls._exists_verdicts(verdicts, constraints, c.subject)
        if not ex:
            return True
        return all(v["state"] == "satisfied" for v in ex)

    @classmethod
    def _missing_subject(cls, verdicts, constraints, c):
        if not c.subject:
            return ""
        ex = cls._exists_verdicts(verdicts, constraints, c.subject)
        if ex and all(v["state"] == "satisfied" for v in ex):
            return ""
        if ex and any(v["state"] == "violated" for v in ex):
            return c.subject
        return ""
