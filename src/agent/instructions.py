"""编辑指令模板：按失败类型生成「只改目标、保留其他」的保护性指令。

策略层只决定「改什么」，指令怎么写交给这里，保证措辞一致。
"""

from ..data.constraints import Constraint, Type

PRESERVE_TAIL = ("Use the input image as the foundation and change only what is needed. "
                 "Keep the existing subjects, framing, background and lighting consistent.")

PRESERVE_SUBJECT = ("Keep the identity, placement and scale of all other subjects unchanged.")


def _plural(w):
    w = (w or "").strip()
    if not w:
        return "objects"
    if w.endswith("s"):
        return w
    if w.endswith("y") and len(w) > 1 and w[-2] not in "aeiou":
        return w[:-1] + "ies"
    return w + "s"


def add_object(c: Constraint):
    n = max(c.target_n, 1)
    obj = _plural(c.subject)
    return (f"Add {n} more {obj} so that there are {n} {obj} in total. "
            f"{PRESERVE_SUBJECT} {PRESERVE_TAIL}")


def remove_object(c: Constraint):
    obj = _plural(c.subject)
    return (f"Remove only the extra {c.subject}, preferring a secondary or background instance, "
            f"so that {c.target_n} {obj} remain. Keep one clear {c.subject} as the main subject. "
            f"{PRESERVE_SUBJECT} {PRESERVE_TAIL}")


def change_attribute(c: Constraint):
    kind, val, subj = c.attr_kind, c.attr_value, c.subject
    if kind == "color":
        head = f"Change the {subj} so that it is {val}."
    elif kind == "material":
        head = f"Change the {subj} so that it is clearly made of {val}."
    elif kind == "pattern":
        head = f"Change the {subj} so that it has a {val} pattern."
    elif kind == "shape":
        head = f"Change the {subj} so that its shape clearly reads as {val}."
    elif kind in ("pose", "state"):
        head = f"Change the {subj}'s pose so that it is clearly {val}."
    else:
        head = f"Change the {subj}'s {kind or 'appearance'} so that it is {val}."
    return f"{head} {PRESERVE_SUBJECT} {PRESERVE_TAIL}"


def change_action(c: Constraint):
    verb, obj, subj = c.action_verb, c.action_object, c.subject
    if obj:
        head = f"Change the scene so that the {subj} is clearly {verb}ing the {obj}."
    else:
        head = f"Change the {subj} so that it is clearly {verb}ing."
    return f"{head} {PRESERVE_SUBJECT} {PRESERVE_TAIL}"


def change_relation(c: Constraint):
    rel = c.relation.replace("_", " ")
    return (f"Move the {_plural(c.subject)} so that they are clearly {rel} the "
            f"{_plural(c.reference)}. "
            f"Do not add or remove any subjects. {PRESERVE_TAIL}")


def default_instruction(c: Constraint):
    return (f"Fix the requirement: {c.text}. {PRESERVE_SUBJECT} {PRESERVE_TAIL}")


def build(c: Constraint, failure_type: str = ""):
    """按约束类型 + 失败原因挑模板；信息不足时退回通用指令。"""
    if c is None:
        return default_instruction(Constraint("c", Type.ATTRIBUTE, "the requirement"))
    lacking = (c.type is Type.ATTRIBUTE and (not c.subject or not c.attr_value)) \
        or (c.type is Type.ACTION and not c.action_verb) \
        or (c.type is Type.SPATIAL and (not c.subject or not c.reference))
    if lacking:
        return default_instruction(c)
    if c.type is Type.COUNT:
        if failure_type == "wrong_count":
            return remove_object(c)
        return add_object(c)
    if failure_type == "occluded":
        return default_instruction(c)
    if c.type is Type.ATTRIBUTE:
        return change_attribute(c)
    if c.type is Type.ACTION:
        return change_action(c)
    if c.type is Type.SPATIAL:
        return change_relation(c)
    return default_instruction(c)
