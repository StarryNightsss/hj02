from dataclasses import dataclass, field
from enum import Enum


class Type(str, Enum):
    COUNT = "count"
    ATTRIBUTE = "attribute"
    SPATIAL = "spatial"
    ACTION = "action"


FAMILY_ORDER = [Type.COUNT, Type.SPATIAL, Type.ATTRIBUTE, Type.ACTION]
"""依赖顺序：物体存在 → 布局 → 属性 → 动作。

物体不存在时改属性没意义；布局重采样会移动实例，可能作废属性编辑。
"""

FAMILY_RANK = {t: i for i, t in enumerate(FAMILY_ORDER)}


@dataclass
class Constraint:
    id: str
    type: Type
    text: str
    subject: str = ""
    params: dict = field(default_factory=dict)

    def to_dict(self):
        return {"id": self.id, "type": self.type.value, "text": self.text,
                "subject": self.subject, "params": self.params}

    @classmethod
    def from_dict(cls, d):
        raw = d.get("type")
        try:
            t = Type(raw)
        except ValueError:
            t = Type.ATTRIBUTE
        return cls(d["id"], t, d.get("text", ""), d.get("subject", ""), d.get("params") or {})

    # ---- 语义访问器：策略和诊断都靠这几个判断，避免到处 `.get("params")` ----

    @property
    def family_rank(self):
        return FAMILY_RANK.get(self.type, len(FAMILY_RANK))

    @property
    def mode(self):
        """count 约束的子模式：exact / exist / at_least。"""
        return self.params.get("mode", "")

    @property
    def is_existence(self):
        return self.type is Type.COUNT and self.mode == "exist"

    @property
    def target_n(self):
        try:
            return int(self.params.get("n", 1))
        except (TypeError, ValueError):
            return 1

    @property
    def relation(self):
        return self.params.get("relation", "")

    @property
    def reference(self):
        return self.params.get("reference", "")

    @property
    def attr_value(self):
        return self.params.get("value", "")

    @property
    def attr_kind(self):
        return self.params.get("attr", "")

    @property
    def action_verb(self):
        return self.params.get("action", "")

    @property
    def action_object(self):
        return self.params.get("object", "")
