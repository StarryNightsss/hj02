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


class FrozenDict(dict):
    """JSON-compatible read-only mapping; nested values are frozen too."""
    def _deny(self, *args, **kwargs):
        raise TypeError("Frozen constraint parameters")

    __setitem__ = __delitem__ = clear = pop = popitem = setdefault = update = __ior__ = _deny

    def __deepcopy__(self, memo):
        return self


def freeze_value(value):
    if isinstance(value, dict):
        return FrozenDict({k: freeze_value(v) for k, v in value.items()})
    if isinstance(value, (list, tuple)):
        return tuple(freeze_value(v) for v in value)
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    raise TypeError("Constraint parameters must contain JSON values")


def thaw_value(value):
    if isinstance(value, dict):
        return {k: thaw_value(v) for k, v in value.items()}
    if isinstance(value, tuple):
        return [thaw_value(v) for v in value]
    return value


class FrozenConstraints(tuple):
    """Immutable task collection shared by preparation and every method."""

    def ids(self):
        return [c.id for c in self]

    def by_id(self, cid):
        return next((c for c in self if c.id == cid), None)

    def of_type(self, constraint_type):
        return [c for c in self if c.type == constraint_type]


def freeze(constraints):
    from .entities import validate_bindings
    constraints = tuple(constraints)
    validate_bindings(constraints)
    return FrozenConstraints(constraints)


@dataclass(frozen=True)
class Constraint:
    id: str
    type: Type
    text: str
    subject: str = ""
    params: dict = field(default_factory=dict)
    subject_id: str = ""
    reference_id: str = ""
    object_id: str = ""

    def __post_init__(self):
        object.__setattr__(self, "params", freeze_value(self.params))

    def to_dict(self):
        return {"id": self.id, "type": self.type.value, "text": self.text,
                "subject": self.subject, "params": thaw_value(self.params),
                "subject_id": self.subject_id, "reference_id": self.reference_id, "object_id": self.object_id}

    @classmethod
    def from_dict(cls, d):
        raw = d.get("type")
        try:
            t = Type(raw)
        except ValueError:
            t = Type.ATTRIBUTE
        return cls(d["id"], t, d.get("text", ""), d.get("subject", ""), d.get("params") or {},
                   d.get("subject_id", ""), d.get("reference_id", ""), d.get("object_id", ""))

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

    @property
    def action_relation(self):
        return self.params.get("action_relation")

    @property
    def action_phrase(self):
        return " ".join(x for x in (self.action_verb, self.action_relation) if x)
