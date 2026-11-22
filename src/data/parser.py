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

from copy import deepcopy

from ..core.provenance import redact
from ..skills.registry import registry
from . import expand
from .constraints import Type
from .entities import EntityTable, validate_conflicts, validate_bindings, binding_id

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
        self.last_trace = {}

    def parse(self, prompt):
        self.last_entities = []
        self.last_trace = {"status": "running", "stage": "objects", "requests": []}
        try:
            result = self._parse(prompt)
        except Exception as exc:
            self.last_trace.update(status="failed", error=redact(deepcopy(
                getattr(exc, "details", {"type": type(exc).__name__, "message": str(exc)}))))
            raise
        self.last_trace["status"] = "completed"
        return result

    def _request(self, stage, system, prompt):
        self.last_trace["stage"] = stage
        entry = {"stage": stage, "status": "running"}
        self.last_trace["requests"].append(entry)
        try:
            output = self.chat.complete_json(system, prompt)
        except Exception as exc:
            entry.update(status="failed", error_type=type(exc).__name__)
            raise
        entry.update(status="completed", response=redact(deepcopy(output)))
        return output

    def _parse(self, prompt):
        reg = registry()

        objects = _retry(self._objects, prompt, reg.get(*OBJECTS_SKILL))
        table = EntityTable(objects)
        self.last_trace["entities"] = redact(deepcopy(table.rows))
        raw = list(expand.expand_count([{**r, "label": r["description"]} for r in table.rows]))
        context = table.payload(prompt)

        for a in _retry(self._attributes, context, reg.get(*ATTRIBUTE_SKILL)):
            params = a.get("params") if isinstance(a.get("params"), dict) else a
            attr = str(params.get("attr") or "").strip()
            value = str(params.get("value") or "").strip()
            subject = str(a.get("subject") or "").strip()
            subject_id = binding_id(a, "subject_id")
            # 丢弃信息不全的提取：没有主体、没有值、或值是占位词的都算无效
            if (not subject and not subject_id) or not attr or not value or value.lower() in _PLACEHOLDER:
                continue
            raw.append({"type": "attribute", "subject": subject,
                        "subject_id": subject_id,
                        "params": {"attr": attr, "value": value}})

        rels = _retry(self._relations, context, reg.get(*SPATIAL_SKILL))
        raw.extend(expand.expand_spatial(rels))

        for c in _retry(self._actions, context, reg.get(*ACTION_SKILL)):
            raw.append(c)

        self.last_trace["stage"] = "binding"
        self.last_trace["unbound_constraints"] = redact(deepcopy(raw))
        try:
            bound = table.bind(raw)
        finally:
            self.last_trace["binding_normalizations"] = deepcopy(table.normalizations)
        self.last_trace["stage"] = "validation"
        from .actions import preserve_action
        action_changes = self.last_trace["action_normalizations"] = []
        for row in bound:
            if row.get("type") == "action":
                preserve_action(prompt, row, table.rows, action_changes)
        validate_bindings(bound)
        validate_conflicts(bound)
        from .spatial import filter_spatial
        self.last_trace["stage"] = "spatial_source"
        source_trace = self.last_trace["spatial_source"] = {}
        bound = filter_spatial(prompt, bound, table.rows, source_trace)
        self.last_entities = table.rows
        cleaned = [expand.render_text(c) for c in bound]
        return expand.index(expand.dedupe(cleaned))

    # ------------------------------------------------------------------

    def _objects(self, prompt, skill):
        out = self._request("objects", self._body(skill, "numeral-table.md"), prompt)
        objs = out.get("objects") if isinstance(out, dict) else None
        return objs or []

    def _attributes(self, prompt, skill):
        out = self._request("attributes",
            self._body(skill, "attribute-lexicon.md", "extraction-rules.md"), prompt)
        return _items(out, "constraints", "attributes")

    def _relations(self, prompt, skill):
        out = self._request("spatial",
            self._body(skill, "relation-table.md", "extraction-rules.md"), prompt)
        return _items(out, "constraints", "relations")

    def _actions(self, prompt, skill):
        out = self._request("actions", self._body(skill, "extraction-rules.md"), prompt)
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
