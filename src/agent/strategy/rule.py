"""规则策略：由人预先规定「什么时候编辑、什么时候重来」。

默认动作是 edit —— 图已经在了，在它上面改最省。

只有四种情况才 resample：
  ① 修不完   阻塞条数超过剩余预算，逐个修来不及
  ② 底图太差 覆盖率低于阈值，改动量太大
  ③ 改不动   同一张图上编辑过多次且分数无提升
  ④ 删实例   数量过多，删除会破坏其它已满足的约束

关键细节：edit 计数只在「同一张图」内累计。一旦 resample 换了底图，
之前的失败经验就作废 —— 否则新图上会立刻被判成「改不动」，陷入
resample 死循环。
"""

from ...data.constraints import Type
from .. import instructions
from .base import Action, Decider, rank_blocking

IMPROVE_EPS = 0.05
LOW_COVERAGE = 0.3
MAX_RESAMPLE = 2          # 连续两次换底图都没改善，就别再换了


class RulePolicy(Decider):
    name = "rule"

    def __init__(self, max_repair=2, min_coverage=LOW_COVERAGE,
                 max_resample=MAX_RESAMPLE):
        self.max_repair = max_repair
        self.min_coverage = min_coverage
        self.max_resample = max_resample

    def choose(self, ws, verdicts, diagnoses=None):
        ranked = rank_blocking(verdicts, ws.constraints)
        if not ranked:
            return Action("accept", reason="全部约束 satisfied")

        reason = self._resample_reason(ws, verdicts, ranked)
        if reason:
            return Action("resample", ranked[0]["constraint_id"], reason=reason)

        cmap = {c.id: c for c in ws.constraints}
        dmap = {d.constraint_id: d for d in (diagnoses or [])}
        target = self._pick_target(ws, ranked, cmap)
        cid = target["constraint_id"]
        return self._edit(ws, cid, cmap.get(cid), dmap.get(cid))

    # ---------------------------------------------------------- 是否重来

    def _resample_reason(self, ws, verdicts, ranked):
        blocking = len(ranked)
        total = len(verdicts)
        budget_left = max(self._budget_left(ws), 0)
        ratio = (total - blocking) / total if total else 0.0

        # ① 修不完：阻塞条数严格超过剩余预算（相等时正好每步修一条，仍可 edit）
        if blocking > budget_left and self._resample_budget_left(ws):
            return (f"阻塞 {blocking} 条 > 剩余预算 {budget_left} 次，"
                    f"逐条编辑来不及 → 重采样换底图")
        # ② 底图太差：改动量超出编辑能力。只剩一条待修时不算太差
        if (ratio < self.min_coverage and blocking > 1
                and self._resample_budget_left(ws)):
            return (f"覆盖率 {ratio:.0%} < {self.min_coverage:.0%}，"
                    f"底图太差，改动量超出编辑能力 → 重采样")
        # ③ 改不动：同一张图上编辑达上限且无提升
        stuck = [v["constraint_id"] for v in ranked if self._stuck(ws, v)]
        if stuck and self._resample_budget_left(ws):
            return f"{stuck[0]} 在当前图上已编辑 {self.max_repair} 次无提升 → 重采样"
        # ④ 删实例风险高
        extra = [v["constraint_id"] for v in ranked if self._is_extra_count(ws, v)]
        if extra and self._resample_budget_left(ws):
            return f"{extra[0]} 数量过多，删除实例会破坏其它约束 → 重采样"
        return ""

    def _stuck(self, ws, v):
        """同一约束在「当前这张图」上编辑达上限，且分数相比编辑前没提升。"""
        cid = v["constraint_id"]
        edits = self._edits_on_current_image(ws, cid)
        if len(edits) < self.max_repair:
            return False
        if ws.transitions:
            recent = [t for t in ws.transitions if t["action"].get("kind") == "edit"
                      and t["action"].get("constraint_id") == cid][-self.max_repair:]
            from ...verifier.observation import target_change
            def target(values):
                return next((x for x in values if x["constraint_id"] == cid), None)
            return len(recent) >= self.max_repair and not any(
                t["status"] == "verified" and not t.get("regressed") and target_change(target(t["before"]), target(t["after"])).get("improved")
                for t in recent)
        before = [self._score_at(ws, cid, r.round_no - 1) for r in edits if r.round_no > 1]
        base = max(before) if before else 0.0
        return float(v.get("score", 0.0)) <= base + IMPROVE_EPS

    def _edits_on_current_image(self, ws, cid):
        """只统计最近一次 resample 之后的 edit —— 换图等于清零。"""
        rounds = ws.rounds
        last_resample = 0
        for r in rounds:
            if r.action.get("kind") == "resample":
                last_resample = r.round_no
        return [r for r in rounds
                if r.round_no > last_resample
                and r.action.get("kind") == "edit"
                and r.action.get("constraint_id") == cid]

    def _resample_budget_left(self, ws):
        """重采样还没被证明无效时，才允许再来一次。

        两条判据：连续次数没过上限；且之前每次重采样之后阻塞数确实变少了。
        重采样后约束一条没变，说明换图解决不了这个问题，再换就是浪费预算。
        """
        streak = 0
        for r in reversed(ws.rounds):
            if r.action.get("kind") != "resample":
                break
            streak += 1
        if streak >= self.max_resample:
            return False
        return not self._resample_useless(ws)

    @staticmethod
    def _resample_useless(ws):
        """上一次重采样有没有让阻塞数下降。下降过就还算有用。"""
        transitions = [t for t in ws.transitions if t["action"].get("kind") in ("generate", "resample")]
        if transitions:
            last = transitions[-1]
            if last["status"] != "verified":
                return True
            coverage = lambda values: sum(v["state"] == "satisfied" for v in values)
            return coverage(last["after"]) <= coverage(last["before"])
        # Legacy records have ambiguous action semantics; use the latest pair only.
        for i in range(len(ws.rounds) - 1, -1, -1):
            r = ws.rounds[i]
            if r.action.get("kind") == "resample":
                return i == 0 or len(r.blocking) >= len(ws.rounds[i - 1].blocking)
        return False

    def _is_extra_count(self, ws, v):
        c = next((x for x in ws.constraints if x.id == v["constraint_id"]), None)
        if c is None or c.type is not Type.COUNT:
            return False
        from ...verifier.grounding import count_repair_plan
        plan = count_repair_plan(v, c)
        if plan:
            return plan["operation"] == "remove" and not plan["localizable"]
        evidence = (v.get("evidence") or "").lower()
        return any(w in evidence for w in ("多了", "额外", "多余", "extra", "too many"))

    @staticmethod
    def _budget_left(ws):
        cap = getattr(ws, "budget", None)
        return (cap if isinstance(cap, int) else 8) - ws.ledger.exec

    # ---------------------------------------------------------- 选哪个改

    def _pick_target(self, ws, ranked, cmap):
        """优先挑依赖已满足、且在当前图上还没试过的目标。"""
        fresh = [v for v in ranked
                 if not self._edits_on_current_image(ws, v["constraint_id"])]
        pool = fresh or ranked
        for v in pool:
            c = cmap.get(v["constraint_id"])
            if c is None or c.type is Type.COUNT:
                return v
        return pool[0]

    def _edit(self, ws, cid, c, d):
        failure = d.failure_type if d else ""
        instruction = instructions.build(c, failure, ws.constraints)
        # LLM diagnosis remains advisory; the execution boundary uses grounded_edit.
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
