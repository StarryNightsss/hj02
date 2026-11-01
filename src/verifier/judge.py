import json

from ..skills.registry import registry
from .state import State, Verdict

VERIFY_SKILL = ("verify", "judge")

REF_BY_TYPE = {
    "count": "count.md",
    "attribute": "attribute.md",
    "spatial": "spatial.md",
    "action": "action.md",
}


def build_prompt(constraints):
    """技能正文 + 按当前约束出现的类型按需挂上对应细则（渐进披露第二层）。"""
    skill = registry().get(*VERIFY_SKILL)
    seen, refs = set(), []
    for c in constraints:
        t = c.type.value
        if t in seen:
            continue
        seen.add(t)
        ref = REF_BY_TYPE.get(t)
        if ref:
            body = skill.ref(ref)
            if body:
                refs.append(f"\n## {t} 判定细则\n{body}")
    text = skill.body + "\n".join(refs)
    return text + "\n\n约束列表：\n" + json.dumps(
        [c.to_dict() for c in constraints], ensure_ascii=False)


def _index(constraints):
    return {c.id: c for c in constraints}


def parse_output(out, constraints):
    """输出防御：漏条补 uncertain，非法值降级，多余条忽略，顺序对齐输入。"""
    known = _index(constraints)
    seen, verdicts = set(), []
    for item in (out.get("verdicts") or []):
        if not isinstance(item, dict):
            continue
        v = Verdict.from_dict(item)
        if v.constraint_id in seen or v.constraint_id not in known:
            continue
        seen.add(v.constraint_id)
        verdicts.append(v)
    for c in constraints:
        if c.id not in seen:
            verdicts.append(Verdict(c.id, State.UNC, "验证器未返回该约束", 0.0, ""))
    order = {c.id: i for i, c in enumerate(constraints)}
    return sorted(verdicts, key=lambda v: order[v.constraint_id])


RETRY = 2
BACKOFF = 1.5


def _retry(fn):
    """可重试错误（5xx / timeout / 连接断开）自动重试。"""
    import time

    from ..core.errors import classify
    last = None
    for attempt in range(RETRY + 1):
        try:
            return fn()
        except Exception as e:
            last = e
            if classify(e, "judge").retryable and attempt < RETRY:
                time.sleep(BACKOFF)
                continue
            raise
    raise last


class VLMJudge:
    def __init__(self, chat):
        self.chat = chat

    def verify(self, image_ref, constraints):
        text = build_prompt(constraints)
        out = _retry(lambda: self.chat.vision_json(text, image_ref))
        return parse_output(out, constraints)
