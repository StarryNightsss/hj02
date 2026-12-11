"""诊断器：把「哪里不对」变成「怎么改」。

规则诊断不调 LLM，按约束类型 + 证据关键词推断 failure_type 与 localizable，
再用 instructions 模板生成可直接执行的编辑指令——占位符式的
"Fix the failed requirement of cN" 对模型没有任何指导意义。
"""

import json
from dataclasses import asdict, dataclass

from ..data.constraints import Type
from ..skills.registry import registry
from ..verifier.observation import repair_target
from ..verifier.grounding import count_repair_plan
from . import instructions

MISSING_WORDS = ("没有", "缺少", "缺失", "未出现", "不存在", "未能找到", "看不到",
                 "absent", "missing", "no ")
EXTRA_WORDS = ("多了", "额外", "多余", "重复出现", "extra", "too many")
STATIC_WORDS = ("石雕", "雕塑", "塑像", "statue", "sculpture")

TYPE_DEFAULT = {
    Type.COUNT: ("missing_object", True),
    Type.ATTRIBUTE: ("wrong_attribute", True),
    Type.SPATIAL: ("wrong_relation", True),
    Type.ACTION: ("wrong_action", True),
}

DIAGNOSE_SKILL = ("diagnose", "rootcause")


@dataclass
class Diagnosis:
    constraint_id: str
    failure_type: str
    localizable: bool
    edit_instruction: str
    reason: str = ""
    source: str = "rule"     # rule | llm：决定指令模板是否让位给诊断原文
    difficulty: str = "unknown"
    confidence: float = 0.0
    recommendation: str = "inspect_or_try_edit"
    evidence: str = ""

    def to_dict(self):
        return asdict(self)


def build_prompt():
    """根因技能正文 + 分类表 + 可修性判据。"""
    skill = registry().get(*DIAGNOSE_SKILL)
    parts = [skill.body]
    for ref in ("taxonomy.md", "localizability.md"):
        body = skill.ref(ref)
        if body:
            parts.append(body)
    return "\n\n".join(parts)


class RuleDiagnoser:
    """按约束类型 + 证据关键词推断，不调 LLM。"""

    def diagnose(self, verdicts, constraints=None):
        cmap = {c.id: c for c in (constraints or [])}
        out = []
        for v in verdicts:
            if not repair_target(v):
                continue
            c = cmap.get(v["constraint_id"])
            ctype = c.type if c is not None else None
            failure, localizable = TYPE_DEFAULT.get(ctype, ("ambiguous", False))
            evidence_text = v.get("evidence") or ""
            plan = count_repair_plan(v, c) if c is not None else None
            if plan:
                evidence_text = (f"Observed {plan['observed']}, target {plan['target']}; "
                                 f"{plan['operation']} {plan['difference']}. "
                                 "Complete model-reported inventory; not independent pixel confirmation.")
            evidence = evidence_text.lower()

            if ctype is Type.COUNT:
                obs = v.get("observation", {})
                observed, expected = obs.get("observed_count"), obs.get("expected_count")
                comparable = (v.get("observation_status") == "validated" and
                              type(observed) is int and type(expected) is int)
                if "ambiguous_instance_structure" in v.get("issues", []):
                    failure, localizable = "ambiguous", True
                elif (comparable and observed > expected and obs.get("mode") == "exact") or (not comparable and any(w in evidence for w in EXTRA_WORDS)):
                    failure, localizable = "wrong_count", bool(plan and plan["localizable"])
                elif (comparable and observed < expected) or (not comparable and any(w in evidence for w in MISSING_WORDS)):
                    failure, localizable = "missing_object", True
            out.append(Diagnosis(
                v["constraint_id"], failure, localizable,
                (instructions.grounded_edit(c, list(cmap.values()), "layout", observation=v)
                 if "ambiguous_instance_structure" in v.get("issues", []) and c else
                 instructions.grounded_edit(c, list(cmap.values()), "layout", observation=v) if plan and localizable else
                 instructions.build(c, failure) if localizable else ""),
                f"规则诊断：{ctype.value if ctype else '?'} 类，"
                f"证据「{evidence_text}」；修复难度是路线建议，并非不可修复结论", source="rule",
                difficulty="high" if not localizable else "unknown" if not evidence else "moderate",
                confidence=0.5 if evidence else 0.0,
                recommendation="consider_alternative" if not localizable else "try_grounded_edit",
                evidence=evidence_text))
        return out


class LLMDiagnoser:
    """让 LLM 给出结构化归因；失败时回退规则诊断。"""

    def __init__(self, chat):
        self.chat = chat
        self.fallback = RuleDiagnoser()

    def diagnose(self, verdicts, constraints=None):
        bad = [v for v in verdicts if repair_target(v)]
        if not bad:
            return []
        cmap = {c.id: c for c in (constraints or [])}
        payload = {"verdicts": bad,
                   "constraints": [cmap[v["constraint_id"]].to_dict()
                                   for v in bad if v["constraint_id"] in cmap]}
        try:
            out = self.chat.complete_json(build_prompt(), json.dumps(payload, ensure_ascii=False))
            got = {d.get("constraint_id"): d for d in (out.get("diagnoses") or [])
                   if isinstance(d, dict)}
        except Exception:
            return self.fallback.diagnose(verdicts, constraints)
        result = []
        for v in bad:
            d = got.get(v["constraint_id"])
            if not d:
                result.extend(self.fallback.diagnose([v], constraints))
                continue
            result.append(Diagnosis(v["constraint_id"],
                                    str(d.get("failure_type") or "ambiguous"),
                                    d.get("localizable") is True,
                                    str(d.get("edit_instruction") or ""),
                                    str(d.get("reason") or ""), source="llm",
                                    difficulty=d.get("difficulty") if d.get("difficulty") in
                                    ("low", "moderate", "high", "unknown") else "unknown",
                                    confidence=_confidence(d.get("confidence")),
                                    recommendation="try_grounded_edit" if d.get("localizable") is True
                                    else "consider_alternative", evidence=v.get("evidence", "")))
        return result


def _confidence(value):
    import math
    return float(value) if type(value) in (int, float) and math.isfinite(value) and 0 <= value <= 1 else 0.0


def apply_history(diagnoses, history):
    """History changes route advice, never the truth of a constraint or repairability."""
    from ..verifier.observation import target_change
    for d in diagnoses:
        attempts = [t for t in history if t.get("action", {}).get("constraint_id") == d.constraint_id
                    and t.get("action", {}).get("kind") == "edit"][-2:]
        def target(values):
            return next((v for v in values if v["constraint_id"] == d.constraint_id), None)
        if len(attempts) == 2 and not any(t.get("status") == "verified" and not t.get("regressed") and
                target_change(target(t["before"]), target(t["after"])).get("improved") for t in attempts):
            d.recommendation = "switch_strategy_or_parent"
            d.reason += "; two recent attempts show no observed target gain; not proof of impossibility"
    return diagnoses
def diagnose_vector(diagnoser, vector, constraints, history=(), enabled=True):
    """Keep report errors out of image repair while preserving history feedback."""
    from ..verifier.observation import repair_target
    blocking = [v for v in vector.blocking() if repair_target(v)] if enabled else []
    if not blocking:
        return []
    diagnosed = diagnoser.diagnose([v.to_dict() for v in blocking], list(constraints))
    ids = {v.constraint_id for v in blocking}
    return apply_history([d for d in diagnosed if d.constraint_id in ids], history)
