
from ..skills.registry import registry
from . import expand
from .constraints import Type

OBJECTS_SKILL = ("extract", "objects")
STRUCTURE_SKILL = ("extract", "structure")
ACTION_SKILL = ("extract", "action")

RETRY = 2
BACKOFF = 1.5


def _retry(fn, *args):
    """可重试错误自动重试；终态错误直接抛出。"""
    import time

    from ..core.errors import classify
    for attempt in range(RETRY + 1):
        try:
            return fn(*args)
        except Exception as e:
            if classify(e, "parse").retryable and attempt < RETRY:
                time.sleep(BACKOFF)
                continue
            raise


class Parser:
    """四路提取：物体清单 → 确定性展开 count → 结构标注 → 动作 → 合并去重编号。

    LLM 只做语义标注；「每个物体必须产出哪几条约束」由 expand 保证。
    """

    def __init__(self, chat):
        self.chat = chat

    def parse(self, prompt):
        reg = registry()
        objects = _retry(self._objects, prompt, reg.get(*OBJECTS_SKILL))
        raw = list(expand.expand_count(objects))

        struct = _retry(self._structure, prompt, reg.get(*STRUCTURE_SKILL))
        for a in struct.get("attributes") or []:
            raw.append({"type": "attribute",
                        "subject": a.get("subject", ""),
                        "params": {"attr": a.get("attr", ""), "value": a.get("value", "")}})
        raw.extend(expand.expand_spatial(struct.get("relations") or []))

        for c in _retry(self._actions, prompt, reg.get(*ACTION_SKILL)):
            raw.append(c)

        cleaned = [expand.render_text(c) for c in raw]
        return expand.index(expand.dedupe(cleaned))

    # ------------------------------------------------------------------

    def _objects(self, prompt, skill):
        out = self.chat.complete_json(self._with_ref(skill, "numeral-table.md"), prompt)
        objs = out.get("objects") if isinstance(out, dict) else None
        return objs or []

    def _structure(self, prompt, skill):
        parts = [skill.body]
        for ref in ("relation-table.md", "attribute-lexicon.md"):
            body = skill.ref(ref)
            if body:
                parts.append(body)
        out = self.chat.complete_json("\n\n".join(parts), prompt)
        return out if isinstance(out, dict) else {}

    def _actions(self, prompt, skill):
        out = self.chat.complete_json(self._with_ref(skill, "extraction-rules.md"), prompt)
        items = out.get("constraints") if isinstance(out, dict) else []
        return [c for c in (items or [])
                if isinstance(c, dict) and c.get("type") == Type.ACTION.value]

    @staticmethod
    def _with_ref(skill, ref):
        body = skill.ref(ref)
        return f"{skill.body}\n\n{body}" if body else skill.body
