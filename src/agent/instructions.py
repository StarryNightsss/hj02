"""编辑指令模板：按失败类型生成「只改目标、保留其他」的保护性指令。

策略层只决定「改什么」，指令怎么写交给这里，保证措辞一致。
动作类最难，按动词分别给出模型能直接执行的改法——
泛泛一句 "make them playing" 对图像模型没有信息量。
"""

from ..data.constraints import Constraint, Type

PRESERVE_TAIL = ("Use the input image as the foundation and change only what is needed. "
                 "Keep the existing subjects, framing, background and lighting consistent.")

PRESERVE_SUBJECT = ("Keep the identity, placement and scale of all other subjects unchanged.")

# 动作类：给出具体的画面改动，而不是把动词复述一遍
ACTION_HINTS = {
    "play": ("Change the pose of every subject so that they face each other with front limbs "
             "extended toward one another, leaning in as if mid-game, and place a small toy "
             "between them. Replace any stiff statue look with soft, lively bodies in motion."),
    "chase": ("Change the pose so that one subject leans forward mid-stride behind the other, "
              "with both facing the same direction and a clear gap between them, and add "
              "motion cues such as lifted paws or dust kicked up."),
    "jump": ("Lift the subjects fully off the ground with all limbs extended in mid-air, "
             "removing any ground contact shadows directly beneath them, and tilt the bodies "
             "upward to read as a leap."),
    "hold": ("Change the pose so that the subject's limbs clearly wrap around or support the "
             "object, with the object resting against the body and no gap between them."),
    "ride": ("Change the pose so that the subject sits astride the back of the other, with "
             "its limbs on either side and clear body contact."),
    "throw": ("Change the pose so that the arm is drawn back and extended, with the object "
              "already leaving the hand and a visible gap between hand and object."),
    "carry": ("Change the pose so that the object is lifted and supported by the subject while "
              "both move together, keeping the object in contact with the body."),
}


def _plural(w):
    w = (w or "").strip()
    if not w:
        return "objects"
    if w.endswith("s"):
        return w
    if w.endswith("y") and len(w) > 1 and w[-2] not in "aeiou":
        return w[:-1] + "ies"
    if w.endswith(("x", "z", "ch", "sh")):
        return w + "es"
    return w + "s"


def add_object(c: Constraint):
    n = max(c.target_n, 1)
    obj = _plural(c.subject)
    return (f"Add {n} more {obj} so that there are {c.target_n} {obj} in total. "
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
        head = (f"Change the surface of the {subj} so that it clearly reads as {val}, "
                f"with the texture and highlights of that material.")
    elif kind == "pattern":
        head = f"Change the {subj} so that it has a {val} pattern."
    elif kind == "shape":
        head = f"Change the {subj} so that its shape clearly reads as {val}."
    elif kind in ("pose", "state"):
        head = f"Change the {subj}'s pose so that it is clearly {val}."
    else:
        head = f"Change the {subj}'s {kind or 'appearance'} so that it is {val}."
    return f"{head} {PRESERVE_SUBJECT} {PRESERVE_TAIL}"


VERB_KEYS = {
    "playing": "play", "play": "play",
    "chasing": "chase", "chase": "chase",
    "jumping": "jump", "jump": "jump",
    "holding": "hold", "hold": "hold",
    "riding": "ride", "ride": "ride",
    "throwing": "throw", "throw": "throw",
    "carrying": "carry", "carry": "carry",
}


def _verb_stem(verb):
    """把动词归一化到模板键。

    用精确映射而不是通用词干化：后者会把 chasing 削成 chas、riding 削成 rid，
    因为这些动词加 ing 时先丢掉了词尾的 e，反向削 ing 就还原不出来。
    """
    v = (verb or "").strip().lower()
    return VERB_KEYS.get(v, v)


def change_action(c: Constraint):
    verb, obj, subj = c.action_verb, c.action_object, c.subject
    stem = _verb_stem(verb)
    hint = ACTION_HINTS.get(stem)
    if hint:
        who = f"the {subj}"
        if obj:
            who += f" and the {obj}"
        return f"{hint} This applies to {who}. {PRESERVE_SUBJECT} {PRESERVE_TAIL}"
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
