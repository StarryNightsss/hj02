"""诊断器：把「哪里不对」变成「怎么改」。

规则诊断不调 LLM，按约束类型 + 证据关键词推断 failure_type 与 localizable，
再用 instructions 模板生成可直接执行的编辑指令——占位符式的
"Fix the failed requirement of cN" 对模型没有任何指导意义。
"""

import json
from dataclasses import asdict, dataclass

from ..data.constraints import Type
from ..skills.registry import registry
from . import instructions

MISSING_WORDS = ("没有", "缺少", "缺失", "未出现", "不存在", "未能找到", "看不到",
                 "absent", "missing", "no ")
EXTRA_WORDS = ("多了", "额外", "多余", "重复出现", "extra", "too many")
STATIC_WORDS = ("静态", "石雕", "雕塑", "塑像", "静止", "无动作", "无交互",
                "static", "statue", "sculpture", "no interaction")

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
            if v["state"] == "satisfied":
                continue
            c = cmap.get(v["constraint_id"])
            ctype = c.type if c is not None else None
            failure, localizable = TYPE_DEFAULT.get(ctype, ("ambiguous", False))
            evidence = (v.get("evidence") or "").lower()

            if ctype is Type.COUNT:
                if any(w in evidence for w in EXTRA_WORDS):
                    failure, localizable = "wrong_count", False
                elif any(w in evidence for w in MISSING_WORDS):
                    failure, localizable = "missing_object", True
            elif ctype is Type.ACTION and any(w in evidence for w in STATIC_WORDS):
                # 证据说主体是静态雕塑、完全没有交互，改一处不会让它动起来
                failure, localizable = "wrong_action", False

            out.append(Diagnosis(
                v["constraint_id"], failure, localizable,
                instructions.build(c, failure) if localizable else "",
                f"规则诊断：{ctype.value if ctype else '?'} 类，"
                f"证据「{v.get('evidence', '')}」", source="rule"))
        return out


class LLMDiagnoser:
    """让 LLM 给出结构化归因；失败时回退规则诊断。"""

    def __init__(self, chat):
        self.chat = chat
        self.fallback = RuleDiagnoser()

    def diagnose(self, verdicts, constraints=None):
        bad = [v for v in verdicts if v["state"] != "satisfied"]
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
                                    bool(d.get("localizable", False)),
                                    str(d.get("edit_instruction") or ""),
                                    str(d.get("reason") or ""), source="llm"))
        return result
