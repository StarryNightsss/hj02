"""确定性展开：LLM 只做语义标注，这里保证「必须产出」的约束一条不少。"""

NUMERALS = {
    "a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11,
    "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16,
    "seventeen": 17, "eighteen": 18, "nineteen": 19, "twenty": 20,
    "single": 1, "pair": 2,
}

RELATION_ALIASES = {
    "to the left of": "left_of", "left of": "left_of", "on the left of": "left_of",
    "to the right of": "right_of", "right of": "right_of",
    "above": "above", "over": "above", "on top of": "above",
    "below": "below", "under": "below", "underneath": "below", "beneath": "below",
    "in front of": "in_front_of", "behind": "behind",
    "inside": "inside", "in": "inside", "within": "inside",
    "near": "near", "next to": "near", "beside": "near",
}


def to_number(word, default=1):
    if isinstance(word, (int, float)):
        return int(word)
    w = str(word or "").strip().lower()
    if w.isdigit():
        return int(w)
    return NUMERALS.get(w, default)


def normalize_relation(word):
    w = str(word or "").strip().lower()
    return RELATION_ALIASES.get(w, w.replace(" ", "_"))


def plural(label):
    w = (label or "object").strip()
    if w.endswith(("x", "z", "ch", "sh")):
        return w + "es"
    if w.endswith("s"):
        return w
    if w.endswith("y") and len(w) > 1 and w[-2] not in "aeiou":
        return w[:-1] + "ies"
    return w + "s"


def expand_count(objects):
    """每个物体一定产出 exact + exist 两条。这是「必须做够」的部分。"""
    out = []
    for obj in objects or []:
        label = str(obj.get("label") or "").strip()
        if not label:
            continue
        n = to_number(obj.get("count"), 1)
        out.append({"type": "count", "subject": label,
                    "params": {"mode": "exact", "n": n},
                    "text": f"How many {plural(label)} are in the image?"})
        out.append({"type": "count", "subject": label,
                    "params": {"mode": "exist", "n": 1},
                    "text": f"Are there any {plural(label)} in the image?"})
    return out


def expand_spatial(relations):
    """把关系规范化成 spatial 约束。

    兼容两种输入：扁平的 {subject, relation, reference}
    与 LLM 常给的 {subject, params: {relation, reference}}。
    """
    out = []
    for r in relations or []:
        params = r.get("params") if isinstance(r.get("params"), dict) else {}
        subj = str(r.get("subject") or "").strip()
        ref = str(r.get("reference") or params.get("reference") or "").strip()
        rel = normalize_relation(r.get("relation") or params.get("relation"))
        if not subj or not ref or not rel:
            continue
        out.append({"type": "spatial", "subject": subj,
                    "params": {"relation": rel, "reference": ref},
                    "text": f"Are the {plural(subj)} {rel.replace('_', ' ')} the {plural(ref)}?"})
    return out


def render_text(c):
    """给 LLM 产出的属性/动作约束补一条可读 text。"""
    t = c.get("type")
    subj = str(c.get("subject") or "").strip()
    params = c.get("params") or {}
    if c.get("text"):
        return c
    if t == "attribute":
        attr, val = params.get("attr", "attribute"), params.get("value", "")
        if attr == "color":
            c["text"] = f"Are the {plural(subj)} {val}?"
        elif attr == "material":
            c["text"] = f"Are the {plural(subj)} made of {val}?"
        else:
            c["text"] = f"Do the {plural(subj)} have {val} {attr}?"
    elif t == "action":
        act, obj = params.get("action", ""), params.get("object", "")
        c["text"] = (f"Is the {subj} {act}ing the {obj}?" if obj
                     else f"Is the {subj} {act}ing?")
    return c


def dedupe(constraints):
    seen, out = set(), []
    for c in constraints:
        if not c.get("text") and not c.get("params"):
            continue
        key = (c.get("type"), str(c.get("subject") or "").lower(), c.get("text", ""))
        if key in seen:
            continue
        seen.add(key)
        out.append(c)
    return out


def index(constraints):
    """统一编号 c1..cn，并保证 type 是合法枚举值。"""
    from .constraints import Constraint, Type
    valid = {t.value for t in Type}
    kept = [c for c in constraints if c.get("type") in valid]
    out = []
    for i, c in enumerate(kept, 1):
        out.append(Constraint.from_dict({**c, "id": f"c{i}"}))
    return out
