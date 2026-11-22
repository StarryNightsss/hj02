"""编辑指令模板：按失败类型生成「只改目标、保留其他」的保护性指令。

策略层只决定「改什么」，指令怎么写交给这里，保证措辞一致。

动作类的具体改法**不在代码里**：`skills/repair/action-hints/SKILL.md`
按动词维护指令片段，这里只负责读出来并拼接。换 benchmark 时改 skill 即可。
"""

from ..data.constraints import Constraint, Type
from ..skills.registry import registry
import json

PRESERVE_TAIL = ("Use the input image as the foundation and change only what is needed. "
                 "Keep the existing subjects, framing, background and lighting consistent.")

PRESERVE_SUBJECT = ("Keep the identity, placement and scale of all other subjects unchanged.")


DETAILS = {
    "pose": {"clear": "Make the target pose visibly legible using subject-appropriate structure.",
             "dynamic": "Use a clearly readable action pose appropriate to the target subject."},
    "spacing": {"separate": "Separate overlapping target participants enough to identify each instance.",
                "readable": "Make the target relative spacing readable without changing required relations."},
    "orientation": {"target": "Align orientation with the frozen target roles and relation."},
    "identity": {"distinct": "Keep each target instance individually identifiable without fused or repeated parts."},
}


def validate_details(details):
    from ..core.errors import HarnessError
    if details is None:
        return {}
    if not isinstance(details, dict) or any(k not in DETAILS or not isinstance(v, str) or v not in DETAILS[k]
                                            for k, v in details.items()):
        raise HarnessError("Invalid structured edit details", "invalid_arguments")
    return dict(details)


def source_verdict(rounds, image, constraint_id):
    for row in reversed(rounds):
        if row.verified and row.image == image:
            return next((v for v in row.verdicts if v["constraint_id"] == constraint_id), None)
    return None


def grounded_edit(target, constraints, strategy="pose", details=None, observation=None, validated_plan=None):
    """编辑目标只取冻结约束；模型可选择构图策略，不能改动作或添加道具。"""
    from ..data.entities import validate_bindings
    from ..core.errors import HarnessError
    constraints = tuple(constraints)
    try:
        validate_bindings((*constraints, target))
    except ValueError as exc:
        raise HarnessError(str(exc), "invalid_entity_binding") from exc
    details = validate_details(details)
    if strategy not in ("pose", "layout", "emphasize"):
        raise ValueError("Invalid repair strategy")
    skill = registry().get("repair", "policy")
    template = skill.ref("grounded-edit.md")
    if not template:
        raise RuntimeError("Missing grounded-edit.md")
    key = _verb_key(target.action_verb)
    if target.type is Type.ACTION:
        hint = action_hints().get(key, target.text)
        if target.action_relation:
            hint += "\nRequired object relation: " + target.action_phrase + " relative to " + target.action_object + "."
            hint += " Make that frozen relation legible; generic airborne posture alone does not establish the object relation."
        if key == "chase":
            hint = skill.ref("chase-edit.md")
    else:
        hint = _build_raw(target)
    if validated_plan and validated_plan["operation"] == "adjust_relation" and target.type is Type.ACTION:
        hint = (f"Adjust the selected acting subjects' configuration relative to the bound object {target.action_object} "
                f"to express the frozen action '{target.action_phrase}'. Preserve supported posture except changes "
                "strictly needed for this relation; do not replace the acting subject with its object.")
    if validated_plan and validated_plan["scope"]["mode"] == "subset":
        hint = "This step modifies only the subject members selected in the validated plan. " + hint
    if target.type is Type.COUNT and observation:
        from ..verifier.evidence import usable_observation
        if "ambiguous_instance_structure" in observation.get("issues", []):
            hint = skill.ref("structure-edit.md")
        elif usable_observation(observation) and observation.get("observation", {}).get("mode") == "exact":
            n = observation["observation"].get("observed_count")
            if type(n) is int and n > target.target_n:
                hint = remove_object(target)
    strategy_hint = skill.ref(f"strategy-{strategy}.md")
    if target.type is Type.ACTION:
        strategy_hint += "\n" + skill.ref(f"strategy-{strategy}-action.md")
    allowed_details = {"identity", "spacing"}
    if target.type in (Type.ACTION, Type.SPATIAL):
        allowed_details.add("orientation")
    if target.type is Type.ACTION or (target.type is Type.ATTRIBUTE and target.attr_kind in ("pose", "state")):
        allowed_details.add("pose")
    extra = " ".join(DETAILS[k][v] for k, v in sorted(details.items()) if k in allowed_details)
    participants = {"subject": target.subject, "action_object": target.action_object,
                    "spatial_reference": target.reference}
    from ..verifier.grounding import repair_focus, count_repair_plan
    focus = repair_focus(observation, target)
    focus_text = ("\nModel-reported regions in this input image (approximate, not masks or ground truth): "
                  + json.dumps(focus, ensure_ascii=False)
                  + "\nUse these only to locate target participants; the frozen requirement defines the change."
                  if focus else "")
    plan = count_repair_plan(observation, target) if observation else None
    if plan:
        focus_text += "\nCount repair route from checked observations: " + json.dumps(plan, ensure_ascii=False)
        focus_text += ("\nChange only the stated count difference. Candidate IDs are alternatives, not a command to remove all. "
                       "Preserve the remaining complete subjects and their required attributes and relations. "
                       "Do not add or remove isolated body parts. If safe removal is unclear, do not invent a target.")
    if validated_plan:
        focus_text += "\nValidated execution plan: " + json.dumps(validated_plan, ensure_ascii=False)
        focus_text += ("\nExecute this step's operation and member scope; the full frozen task remains the acceptance target. "
                       "A subset step does not permit whole-group acceptance from one successful member. "
                       "Preserve other members except movement strictly necessary for the frozen goal.")
    return (template.replace("{target}", json.dumps(target.to_dict(), ensure_ascii=False))
            .replace("{preserve}", json.dumps([c.to_dict() for c in constraints if c.id != target.id],
                                              ensure_ascii=False))
            .replace("{hint}", hint).replace("{strategy}", strategy_hint)
            + "\nTarget participants (readable names): " + json.dumps(participants, ensure_ascii=False)
            + focus_text
            + "\nApply the requested change to these participants and their required relation. "
            "Changes only to background color, contrast, sharpness or texture do not satisfy this edit."
            + "\n" + extra + "\nPreserve all non-target constraints. Allow only movement needed for the target; "
            "do not freeze positions that must change to satisfy it. Do not add unrelated props or actions.")


def preserve_all(constraints, edit_subject=""):
    """列出不能动的实体，比笼统的「其他主体保持不变」有效得多。

    Seedream 的 edit 会把没提到的物体删掉或改材质，
    所以要把「除了改动对象之外还有谁」逐一点名。
    """
    names = []
    for c in constraints or []:
        sub = (getattr(c, "subject", "") or "").strip()
        if sub and sub.lower() != (edit_subject or "").strip().lower() and sub not in names:
            names.append(sub)
    if not names:
        return ("Keep the framing, background and lighting exactly as they are, "
                "and do not remove or alter anything the instruction does not mention.")
    listed = ", ".join(names[:6])
    return (f"Keep every {listed} exactly as it is — same count, same material, "
            f"same position. Do not remove any of them and do not change their surfaces.")

# 动词变形 -> 原形。只收 -ing 会丢词尾 e 的那类（chasing 直接削 ing 会变成 chas）
VERB_KEYS = {
    "play": "play", "playing": "play",
    "chase": "chase", "chasing": "chase",
    "jump": "jump", "jumping": "jump",
    "fly": "fly", "flying": "fly",
    "hover": "hover", "hovering": "hover",
    "fall": "fall", "falling": "fall",
    "swim": "swim", "swimming": "swim",
    "dive": "dive", "diving": "dive",
    "run": "run", "running": "run",
    "walk": "walk", "walking": "walk",
    "climb": "climb", "climbing": "climb",
    "crawl": "crawl", "crawling": "crawl",
    "slide": "slide", "sliding": "slide",
    "roll": "roll", "rolling": "roll",
    "spin": "spin", "spinning": "spin",
    "float": "float", "floating": "float",
    "sink": "sink", "sinking": "sink",
    "land": "land", "landing": "land",
    "hold": "hold", "holding": "hold",
    "carry": "carry", "carrying": "carry",
    "lift": "lift", "lifting": "lift",
    "raise": "raise", "raising": "raise",
    "grab": "grab", "grabbing": "grab",
    "touch": "touch", "touching": "touch",
    "point": "point", "pointing": "point",
    "reach": "reach", "reaching": "reach",
    "catch": "catch", "catching": "catch",
    "wear": "wear", "wearing": "wear",
    "dress": "dress", "dressing": "dress",
    "eat": "eat", "eating": "eat",
    "bite": "bite", "biting": "bite",
    "drink": "drink", "drinking": "drink",
    "sip": "sip", "sipping": "sip",
    "lick": "lick", "licking": "lick",
    "chew": "chew", "chewing": "chew",
    "taste": "taste", "tasting": "taste",
    "ride": "ride", "riding": "ride",
    "drive": "drive", "driving": "drive",
    "throw": "throw", "throwing": "throw",
    "kick": "kick", "kicking": "kick",
    "hit": "hit", "hitting": "hit",
    "punch": "punch", "punching": "punch",
    "shoot": "shoot", "shooting": "shoot",
    "pass": "pass", "passing": "pass",
    "write": "write", "writing": "write",
    "draw": "draw", "drawing": "draw",
    "paint": "paint", "painting": "paint",
    "cook": "cook", "cooking": "cook",
    "cut": "cut", "cutting": "cut",
    "chop": "chop", "chopping": "chop",
    "stir": "stir", "stirring": "stir",
    "pour": "pour", "pouring": "pour",
    "open": "open", "opening": "open",
    "close": "close", "closing": "close",
    "knock": "knock", "knocking": "knock",
    "dig": "dig", "digging": "dig",
    "build": "build", "building": "build",
    "plant": "plant", "planting": "plant",
    "read": "read", "reading": "read",
    "watch": "watch", "watching": "watch",
    "listen": "listen", "listening": "listen",
    "sing": "sing", "singing": "sing",
    "shout": "shout", "shouting": "shout",
    "cry": "cry", "crying": "cry",
    "laugh": "laugh", "laughing": "laugh",
    "smile": "smile", "smiling": "smile",
    "sleep": "sleep", "sleeping": "sleep",
    "wake": "wake", "waking": "wake",
    "smell": "smell", "smelling": "smell",
    "fight": "fight", "fighting": "fight",
    "hug": "hug", "hugging": "hug",
    "kiss": "kiss", "kissing": "kiss",
    "dance": "dance", "dancing": "dance",
    "follow": "follow", "following": "follow",
    "flee": "flee", "fleeing": "flee",
    "hunt": "hunt", "hunting": "hunt",
    "escape": "escape", "escaping": "escape",
    "push": "push", "pushing": "push",
    "pull": "pull", "pulling": "pull",
    "wrestle": "wrestle", "wrestling": "wrestle",
    "talk": "talk", "talking": "talk",
    "look": "look", "looking": "look",
    "feed": "feed", "feeding": "feed",
}

_hints = None
_material_hints = None


def material_hints():
    """从 skill 读材质视觉特征，解析成 {材质: 描述}。读一次后缓存。"""
    global _material_hints
    if _material_hints is not None:
        return _material_hints
    _material_hints = _parse_hints("material-hints")
    return _material_hints


def _parse_hints(skill_name):
    """把 SKILL.md 里 `## key` + 正文段落解析成 {key: 段落}。"""
    out = {}
    try:
        body = registry().get("repair", skill_name).body
    except FileNotFoundError:
        return out
    key, buf = None, []
    for line in body.splitlines():
        if line.startswith("## "):
            if key and buf:
                out[key] = " ".join(" ".join(buf).split())
            key, buf = line[3:].strip().lower(), []
        elif key and line.strip() and not line.startswith("#") and not line.startswith("---"):
            buf.append(line.strip())
    if key and buf:
        out[key] = " ".join(" ".join(buf).split())
    return out


def action_hints():
    """从 skill 读动作指令片段，解析成 {动词原形: 指令}。读一次后缓存。"""
    global _hints
    if _hints is not None:
        return _hints
    _hints = _parse_hints("action-hints")
    return _hints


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


def _one_or_more(n):
    """1 用单数，其余用复数，避免 "1 more raccoons"。"""
    return "1" if n == 1 else str(n)


def add_object(c: Constraint):
    """物体缺失时的指令。

    exist 约束只要求至少出现一只，exact 约束才需要凑够数量——
    两者混用会给出 "add 6 more" 这种把已有数量也算进去的错误指令。
    """
    obj = _plural(c.subject)
    singular = c.subject or "object"
    if c.is_existence:
        return (f"Add a clearly visible {singular} to the scene so that at least one "
                f"{singular} is present. {PRESERVE_SUBJECT} {PRESERVE_TAIL}")
    n = max(c.target_n, 1)
    if n == 1:
        return (f"Add one more {singular} so that exactly one {singular} is visible. "
                f"{PRESERVE_SUBJECT} {PRESERVE_TAIL}")
    return (f"Add more {obj} until exactly {_one_or_more(n)} {obj} are visible, "
            f"counting the ones already in the image. "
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
        hint = material_hints().get(val.strip().lower())
        if hint:
            head = f"Change the surface of the {subj}. {hint}"
        else:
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


def _verb_key(verb):
    v = (verb or "").strip().lower()
    return VERB_KEYS.get(v, v)


def change_action(c: Constraint):
    verb, obj, subj = c.action_verb, c.action_object, c.subject
    hint = action_hints().get(_verb_key(verb))
    if hint:
        roles = f" Subject: {subj}." + (f" Bound object: {obj}." if obj else "")
        if c.action_relation:
            roles += f" Required action phrase: {c.action_phrase} relative to {obj}."
        return f"{hint}{roles} {PRESERVE_SUBJECT} {PRESERVE_TAIL}"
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


def build(c: Constraint, failure_type: str = "", all_constraints=None):
    """按约束类型 + 失败原因挑模板；信息不足时退回通用指令。

    all_constraints 传进来时，会把「除改动对象外还有谁」逐一点名要求保留：
    Seedream 的 edit 会把指令没提到的物体删掉或改材质，笼统的
    「其他主体保持不变」挡不住。
    """
    if c is None:
        return default_instruction(Constraint("c", Type.ATTRIBUTE, "the requirement"))
    base = _build_raw(c, failure_type)
    if all_constraints:
        tail = preserve_all(all_constraints, c.subject)
        if tail not in base:
            base = f"{base} {tail}"
    return base


def _build_raw(c: Constraint, failure_type: str = ""):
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
