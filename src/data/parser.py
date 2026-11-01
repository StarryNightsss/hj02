"""约束解析编排：四路 LLM 提取 + 确定性展开。

分工：
  objects    → 物体清单（含数量）            ← LLM
  attribute  → 每个物体的属性                ← LLM
  spatial    → 物体间的空间关系              ← LLM
  action     → 可见动作                      ← LLM
  expand     → 把物体+数量展开成 count 约束   ← 代码（确定性，不经 LLM）

数量不需要 LLM：objects 已经读出「raccoon count=6」，
从数字生成 exact/exist 两条约束是机械操作，交给代码保证 100% 准确。
"""

from ..skills.registry import registry
from . import expand
from .constraints import Type

OBJECTS_SKILL = ("extract", "objects")
ATTRIBUTE_SKILL = ("extract", "attribute")
SPATIAL_SKILL = ("extract", "spatial")
ACTION_SKILL = ("extract", "action")

RETRY = 2
BACKOFF = 1.5

# LLM 有时会产出「有个属性但值是未知」的条目，这些不该变成约束
_PLACEHOLDER = {"unknown", "n/a", "none", "null", "unspecified", "unknown value"}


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
    """把一句场景描述解析成冻结前的约束列表。

    LLM 只做语义标注；「每个物体必须产出哪几条 count 约束」由 expand 保证。
    """

    def __init__(self, chat):
        self.chat = chat

    def parse(self, prompt):
        reg = registry()

        objects = _retry(self._objects, prompt, reg.get(*OBJECTS_SKILL))
        raw = list(expand.expand_count(objects))

        for a in _retry(self._attributes, prompt, reg.get(*ATTRIBUTE_SKILL)):
            params = a.get("params") if isinstance(a.get("params"), dict) else a
            attr = str(params.get("attr") or "").strip()
            value = str(params.get("value") or "").strip()
            subject = str(a.get("subject") or "").strip()
            # 丢弃信息不全的提取：没有主体、没有值、或值是占位词的都算无效
            if not subject or not attr or not value or value.lower() in _PLACEHOLDER:
                continue
            raw.append({"type": "attribute", "subject": subject,
                        "params": {"attr": attr, "value": value}})

        rels = _retry(self._relations, prompt, reg.get(*SPATIAL_SKILL))
        raw.extend(expand.expand_spatial(rels))

        for c in _retry(self._actions, prompt, reg.get(*ACTION_SKILL)):
            raw.append(c)

        cleaned = [expand.render_text(c) for c in raw]
        return expand.index(expand.dedupe(cleaned))

    # ------------------------------------------------------------------

    def _objects(self, prompt, skill):
        out = self.chat.complete_json(self._body(skill, "numeral-table.md"), prompt)
        objs = out.get("objects") if isinstance(out, dict) else None
        return objs or []

    def _attributes(self, prompt, skill):
        out = self.chat.complete_json(
            self._body(skill, "attribute-lexicon.md", "extraction-rules.md"), prompt)
        return _items(out, "constraints", "attributes")

    def _relations(self, prompt, skill):
        out = self.chat.complete_json(
            self._body(skill, "relation-table.md", "extraction-rules.md"), prompt)
        return _items(out, "constraints", "relations")

    def _actions(self, prompt, skill):
        out = self.chat.complete_json(self._body(skill, "extraction-rules.md"), prompt)
        items = (out.get("constraints") if isinstance(out, dict) else None) or []
        return [c for c in items
                if isinstance(c, dict) and c.get("type") == Type.ACTION.value]

    @staticmethod
    def _body(skill, *refs):
        parts = [skill.body]
        for ref in refs:
            body = skill.ref(ref)
            if body:
                parts.append(body)
        return "\n\n".join(parts)


def _items(out, *keys):
    """从 LLM 输出里取出列表，兼容 options 里的几种 key。"""
    if not isinstance(out, dict):
        return []
    for k in keys:
        got = out.get(k)
        if isinstance(got, list):
            return [c for c in got if isinstance(c, dict)]
    return []
