"""LLM 决策策略：消融对照，规则来自 skills/repair/policy。"""

import json

from ...skills.registry import registry
from .base import Action, Decider

POLICY_SKILL = ("repair", "policy")
TOOLS = [
    {"name": "edit", "description": "对当前图做局部修改", "parameters": {}},
    {"name": "resample", "description": "用改写提示重新生成整张图", "parameters": {}},
    {"name": "accept", "description": "结束并返回当前图", "parameters": {}},
]


class Planner(Decider):
    name = "planner"

    def __init__(self, chat, tools=None):
        self.chat, self.tools = chat, tools or TOOLS
        self._prompt = None

    def prompt(self):
        if self._prompt is None:
            skill = registry().get(*POLICY_SKILL)
            parts = [skill.body]
            body = skill.ref("routing-examples.md")
            if body:
                parts.append(body)
            self._prompt = "\n\n".join(parts)
        return self._prompt

    def choose(self, ws, verdicts, diagnoses=None):
        history = [{"round": r.round_no, "action": r.action.get("kind"),
                    "target": r.action.get("constraint_id"),
                    "scores": {v["constraint_id"]: v.get("score") for v in r.verdicts}}
                   for r in ws.rounds[-4:]]
        user = json.dumps({
            "prompt": ws.prompt,
            "约束": [c.to_dict() for c in ws.constraints],
            "当前判定": verdicts,
            "诊断": [d.to_dict() for d in (diagnoses or [])],
            "历史": history,
            "exec": ws.ledger.exec,
            "可用工具": self.tools,
        }, ensure_ascii=False)
        out = self.chat.complete_json(self.prompt(), user)
        kind = out.get("kind", "resample")
        if kind not in ("edit", "resample", "accept"):
            kind = "resample"
        return Action(kind, out.get("constraint_id", ""), out.get("instruction", ""),
                      out.get("reason", "LLM 决策器"))
