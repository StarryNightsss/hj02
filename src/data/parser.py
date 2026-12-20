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
import re

from ..core.provenance import redact
from ..skills.registry import registry
from . import expand
from .constraints import Type
from .entities import EntityTable, validate_conflicts, validate_bindings, binding_id, norm

OBJECTS_SKILL = ("extract", "objects")
ATTRIBUTE_SKILL = ("extract", "attribute")
SPATIAL_SKILL = ("extract", "spatial")
ACTION_SKILL = ("extract", "action")

RETRY = 2
BACKOFF = 1.5

# LLM 有时会产出「有个属性但值是未知」的条目，这些不该变成约束
_PLACEHOLDER = {"unknown", "n/a", "none", "null", "unspecified", "unknown value"}

# Conservative spelling variants: the attribute lexicon normalizes wooden→wood etc.
_ATTRIBUTE_VARIANTS = {
    "wood": ("wood", "wooden"), "wooden": ("wood", "wooden"),
    "gold": ("gold", "golden"), "golden": ("gold", "golden"),
    "grey": ("grey", "gray"), "gray": ("grey", "gray"),
    "metal": ("metal", "metallic"), "glass": ("glass", "glassy"),
    "stone": ("stone", "stony"), "silver": ("silver", "silvery"),
}


def _stem(word):
    word = word.lower()
    for suffix in ("ing", "ed", "es", "s"):
        if word.endswith(suffix) and len(word) - len(suffix) >= 3:
            word = word[:-len(suffix)]
            break
    if len(word) >= 3 and word[-1] == word[-2] and word[-1] not in "aeiou":
        word = word[:-1]
    return word


def _value_in_prompt(prompt, value, subject=""):
    """The attribute value must appear in the prompt, next to the entity it modifies."""
    text = " ".join(str(prompt or "").lower().split())
    v = " ".join(str(value or "").lower().split())
    if not v:
        return False
    forms = set(_ATTRIBUTE_VARIANTS.get(v, (v,)))
    matched = [form for form in forms if re.search(r"\b" + re.escape(form) + r"\b", text)]
    if not matched:
        stems = {_stem(word) for word in re.findall(r"[a-z]+", text)}
        if _stem(v) not in stems:
            return False
        matched = [v]
    if not subject:
        return True
    subject_forms = {subject.lower(), expand.plural(subject).lower()}
    sub_re = r"\b(?:" + "|".join(re.escape(form) for form in subject_forms) + r")\b"
    if not re.search(sub_re, text):
        # The subject label itself is absent: leave the mismatch to binding.
        return True
    val_re = r"\b(?:" + "|".join(re.escape(form) for form in matched) + r")\b"
    for value_match in re.finditer(val_re, text):
        for subject_match in re.finditer(sub_re, text):
            if subject_match.start() >= value_match.end():
                gap = len(text[value_match.end():subject_match.start()].split())
            elif value_match.start() >= subject_match.end():
                gap = len(text[subject_match.end():value_match.start()].split())
            else:
                continue
            if gap <= 3:
                return True
    return False


def _parseable_count(value):
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return True
    word = str(value or "").strip().lower()
    return word.isdigit() or word in expand.NUMERALS


def _prompt_numeral(prompt, label):
    """Recover a missing/unparsed count from the numeral next to the entity name."""
    text = " ".join(str(prompt or "").lower().split())
    numeral = "|".join(sorted(expand.NUMERALS, key=len, reverse=True))
    forms = {label.lower(), expand.plural(label).lower()}
    noun = "|".join(re.escape(f) for f in sorted(forms, key=len, reverse=True))
    match = re.search(r"\b(" + numeral + r")\b(?:\s+[a-z]+){0,3}\s+(?:" + noun + r")\b", text)
    return expand.NUMERALS[match.group(1)] if match else None


_ATTRIBUTE_LEXICON = None


def _attribute_lexicon():
    """Parse the closed attribute lexicon (word -> attr kind) from the skill reference."""
    global _ATTRIBUTE_LEXICON
    if _ATTRIBUTE_LEXICON is None:
        try:
            text = registry().get(*ATTRIBUTE_SKILL).ref("attribute-lexicon.md") or ""
        except Exception:
            text = ""
        lex = {}
        kind = None
        for line in text.splitlines():
            match = re.match(r"##\s*[^（(]*[（(](\w+)[）)]", line)
            if match:
                kind = match.group(1)
                continue
            if kind is None or not line.strip():
                continue
            if line.lstrip().startswith(("-", "*", "|", "`", "#")):
                continue
            if re.search(r"[\u4e00-\u9fff]", line):
                continue
            for part in re.split(r"[,，/]", line):
                word = part.strip().lower()
                if word and re.fullmatch(r"[a-z][a-z -]*", word):
                    lex[word] = kind
        _ATTRIBUTE_LEXICON = lex
    return _ATTRIBUTE_LEXICON


def _entity_attr_kinds(constraints, entity):
    label = norm(entity.get("label"))
    plural = norm(expand.plural(entity.get("label")))
    kinds = set()
    for c in constraints:
        if c.get("type") != "attribute":
            continue
        params = c.get("params") or {}
        if c.get("subject_id") == entity.get("entity_id") or (
                not c.get("subject_id") and norm(c.get("subject")) in {label, plural}):
            kinds.add(params.get("attr"))
    return kinds


def _fallback_attributes(prompt, entities, constraints):
    """Deterministically recover lexicon attribute words the LLM missed next to an entity."""
    from .spatial import entity_mentions
    lexicon = _attribute_lexicon()
    if not lexicon:
        return []
    text = norm(prompt)
    tokens = list(re.finditer(r"[a-z]+(?:-[a-z]+)*", text))
    out = []
    for start, _end, ids in entity_mentions(prompt, entities):
        before = [t for t in tokens if t.end() <= start]
        if not before:
            continue
        word = before[-1].group()
        kind = lexicon.get(word)
        if not kind:
            continue
        for entity_id in ids:
            entity = next((e for e in entities if e.get("entity_id") == entity_id), None)
            if entity is None or kind in _entity_attr_kinds(constraints, entity):
                continue
            out.append({"type": "attribute", "subject": entity["label"], "subject_id": entity_id,
                        "params": {"attr": kind, "value": word}})
    return out


def _pose_verb(value, verb):
    """Whether a pose adjective ('jumping') is just the -ing form of an action verb."""
    v, verb = (value or "").lower().strip(), (verb or "").lower().strip()
    if not v or not verb or " " in v:
        return False
    forms = {verb, verb + "ing", verb + "s", verb + "ed"}
    if len(verb) > 1:
        forms.add(verb + verb[-1] + "ing")
    if verb.endswith("e"):
        forms.add(verb[:-1] + "ing")
    return v in forms


def _drop_pose_covered_by_action(constraints):
    actions = [c for c in constraints if c.get("type") == "action"]
    if not actions:
        return []
    dropped = []
    for c in constraints:
        params = c.get("params") or {}
        if c.get("type") != "attribute" or params.get("attr") != "pose":
            continue
        if any(a.get("subject_id") == c.get("subject_id")
               and _pose_verb(params.get("value"), (a.get("params") or {}).get("action"))
               for a in actions):
            dropped.append(c)
    return dropped


def _retry(fn, *args):
    from ..core.retry import retry_call
    return retry_call(fn, *args, stage="parse", attempts=RETRY + 1, delay=BACKOFF)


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
        count_fixes = []
        for row in table.rows:
            if _parseable_count(row.get("count")):
                continue
            derived = _prompt_numeral(prompt, row.get("label", ""))
            count_fixes.append({"entity": row.get("label"), "raw": row.get("count"), "fixed": derived})
            if derived is not None:
                row["count"] = derived
        if count_fixes:
            self.last_trace["count_source"] = count_fixes
        self.last_trace["entities"] = redact(deepcopy(table.rows))
        raw = list(expand.expand_count([{**r, "label": r["description"]} for r in table.rows]))
        context = table.payload(prompt)

        rejected_attributes = []
        for a in _retry(self._attributes, context, reg.get(*ATTRIBUTE_SKILL)):
            params = a.get("params") if isinstance(a.get("params"), dict) else a
            attr = str(params.get("attr") or "").strip()
            value = str(params.get("value") or "").strip()
            subject = str(a.get("subject") or "").strip()
            subject_id = binding_id(a, "subject_id")
            # 丢弃信息不全的提取：没有主体、没有值、或值是占位词的都算无效
            if (not subject and not subject_id) or not attr or not value or value.lower() in _PLACEHOLDER:
                continue
            if not _value_in_prompt(prompt, value, subject):
                rejected_attributes.append({"subject": subject, "attr": attr, "value": value,
                                            "reason": "no_explicit_source_value"})
                continue
            raw.append({"type": "attribute", "subject": subject,
                        "subject_id": subject_id,
                        "params": {"attr": attr, "value": value}})
        if rejected_attributes:
            self.last_trace["attribute_source"] = {"rejected": rejected_attributes}

        fallback_attributes = _fallback_attributes(prompt, table.rows, raw)
        if fallback_attributes:
            self.last_trace["attribute_fallback"] = fallback_attributes
            raw.extend(fallback_attributes)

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
        dropped_pose = _drop_pose_covered_by_action(bound)
        if dropped_pose:
            self.last_trace["pose_action_dedupe"] = dropped_pose
            dropped_ids = {id(row) for row in dropped_pose}
            bound = [row for row in bound if id(row) not in dropped_ids]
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
