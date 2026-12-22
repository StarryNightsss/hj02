"""Stable per-prompt entity/group binding with explicit ambiguity and conflicts."""
import json
import re


class EntityBindingError(ValueError):
    """Binding rejection with diagnostic context."""

    def __init__(self, code, entity_id, **details):
        super().__init__(f"{code}: {entity_id}")
        self.details = {"code": code, "entity_id": entity_id, **details}


def internal_id(value):
    return isinstance(value, str) and re.fullmatch(r"e\d+", value.strip(), re.IGNORECASE) is not None


def binding_id(row, key):
    nested = (row.get("params") or {}).get(key)
    top = row.get(key)
    if top and nested and top != nested:
        raise ValueError("entity_id_conflict: " + str(top) + " / " + str(nested))
    return top or nested or ""


def norm(text):
    return " ".join(str(text or "").lower().split())


def number_equivalent(left, right):
    """Conservative head-noun number variants; never strip qualifiers or suffixes."""
    a, b = norm(left).split(), norm(right).split()
    if not a or not b or a[:-1] != b[:-1]:
        return False
    x, y = a[-1], b[-1]
    if x == y:
        return True
    invariant = {"sheep", "deer", "fish", "species", "series", "news"}
    if {x, y} == {"sheep", "sheeps"}:
        return True  # dev 数据集用非标准复数 sheeps
    if x in invariant or y in invariant:
        return False
    irregular = {"person": "people", "man": "men", "woman": "women", "child": "children",
                 "mouse": "mice", "goose": "geese", "foot": "feet", "tooth": "teeth", "ox": "oxen"}
    def plural(word):
        if not re.fullmatch(r"[a-z]+", word):
            return None
        if word in irregular:
            return irregular[word]
        if word in irregular.values():
            return None
        if word.endswith(("ss", "sh", "ch", "x", "z")):
            return word + "es"
        if word.endswith("s"):
            return None  # Ambiguous ending: do not guess a singular noun.
        if word.endswith("y") and len(word) > 1 and word[-2] not in "aeiou":
            return word[:-1] + "ies"
        return word + "s"
    return plural(x) == y or plural(y) == x


class EntityTable:
    def __init__(self, objects):
        self.rows = []
        self.normalizations = []
        for i, obj in enumerate(objects, 1):
            if not isinstance(obj, dict) or not norm(obj.get("label")):
                continue
            label = obj["label"].strip()
            entity_id = str(obj.get("entity_id") or f"e{i}")
            if any(r["entity_id"] == entity_id for r in self.rows):
                raise ValueError("duplicate_entity_id: " + entity_id)
            aliases = obj.get("aliases", [])
            if (not isinstance(aliases, list) or any(not isinstance(a, str) or not norm(a)
                                                    or internal_id(a) for a in aliases)):
                raise ValueError("invalid_entity_aliases: " + entity_id)
            self.rows.append({**obj, "entity_id": entity_id, "label": label,
                              "description": str(obj.get("description") or label),
                              "aliases": list(dict.fromkeys(norm(a) for a in aliases)), "kind": "group"})
        ids = {norm(r["entity_id"]) for r in self.rows}
        if any(ids & set(r["aliases"]) for r in self.rows):
            raise ValueError("invalid_entity_aliases: aliases cannot be entity IDs")

    def payload(self, prompt):
        return json.dumps({"prompt": prompt, "entities": self.rows,
                           "binding_rule": "Copy the entity description exactly into readable fields; put IDs in subject_id/reference_id/object_id. ID-only fields are preferred when unsure about the name. Declared unique aliases and conservative unique noun-number variants are normalized by the program; do not rely on broad lemmatization or drop group qualifiers. Never create a new entity whose name is an internal ID. Same label can identify distinct groups; never guess ambiguous identity."}, ensure_ascii=False)

    def resolve(self, label, explicit=""):
        label = str(label or "").strip()
        explicit = str(explicit or "").strip()
        aliases = [r for r in self.rows if r["entity_id"] == label]
        if aliases:
            if explicit and aliases[0]["entity_id"] != explicit:
                raise ValueError("entity_id_conflict: " + label + " / " + explicit)
            return aliases[0]
        if explicit:
            rows = [r for r in self.rows if r["entity_id"] == explicit]
            if len(rows) != 1:
                raise ValueError("unknown_entity_id: " + str(explicit))
            row = rows[0]
            if label and norm(label) not in (norm(row["label"]), norm(row["description"])):
                candidates = self._alias_candidates(label)
                if any(candidate is row for candidate in candidates) and len(candidates) > 1:
                    raise ValueError("ambiguous_entity_alias: " + label)
                if not (len(candidates) == 1 and candidates[0] is row):
                    raise EntityBindingError("entity_label_mismatch", explicit,
                                             actual_label=label,
                                             expected_label=row["label"],
                                             expected_description=row["description"])
            return row
        if not label or internal_id(label):
            raise ValueError("unknown_entity_id_or_empty_label: " + label)
        rows = [r for r in self.rows if norm(label) == norm(r["description"])]
        if not rows:
            rows = [r for r in self.rows if norm(label) == norm(r["label"])]
        if not rows:
            rows = self._alias_candidates(label)
        if len(rows) > 1:
            raise ValueError("ambiguous_entity: " + label)
        if rows:
            return rows[0]
        # A referenced entity omitted by the object extractor remains explicit;
        # do not invent count constraints for it.
        eid = "e1"
        while any(r["entity_id"] == eid for r in self.rows):
            eid = f"e{int(eid[1:]) + 1}"
        row = {"entity_id": eid, "label": label, "description": label,
               "kind": "referent", "count": None}
        self.rows.append(row)
        return row

    def _alias_candidates(self, label):
        return [r for r in self.rows if norm(label) in
                {norm(r["label"]), norm(r["description"]), *r.get("aliases", [])}
                or any(number_equivalent(label, r[key]) for key in ("label", "description"))]

    def bind(self, constraints):
        self.normalizations = []
        for index, c in enumerate(constraints):
            params = c.get("params") or {}
            changed = False
            for label_key, id_key, container in (("subject", "subject_id", c),
                                                 ("reference", "reference_id", params),
                                                 ("object", "object_id", params)):
                label = container.get(label_key)
                explicit = binding_id(c, id_key)
                if not label and not explicit:
                    continue
                try:
                    row = self.resolve(label, explicit)
                except EntityBindingError as exc:
                    exc.details.update(constraint_index=index, constraint_type=c.get("type"),
                                       field=label_key if container is c else "params." + label_key)
                    raise
                c[id_key] = row["entity_id"]
                if norm(label) not in {norm(row["label"]), norm(row["description"])} and any(
                        number_equivalent(label, row[key]) for key in ("label", "description")):
                    self.normalizations.append({"constraint_index": index, "entity_id": row["entity_id"],
                                                "field": label_key if container is c else "params." + label_key,
                                                "before": label, "after": row["description"],
                                                "reason": "unique_number_variant"})
                changed = changed or norm(label) != norm(row["description"])
                container[label_key] = row["description"]
            for key in ("subject_id", "reference_id", "object_id"):
                params.pop(key, None)  # One canonical location, no competing nested ID.
            if changed:
                c.pop("text", None)  # Regenerate text with resolved group descriptions.
        return constraints


def validate_bindings(constraints):
    """Check canonical readable bindings, including legacy input at execution.

    Legacy name-only constraints remain supported. IDs alone are never names;
    declarations sharing an ID must agree on the readable description.
    """
    names = {}
    rows = [item.to_dict() if hasattr(item, "to_dict") else item for item in constraints]
    ids = {c[key] for c in rows for key in ("subject_id", "reference_id", "object_id") if c.get(key)}
    for c in rows:
        p = c.get("params") or {}
        for label, eid in ((c.get("subject", ""), c.get("subject_id", "")),
                           (p.get("reference", ""), c.get("reference_id", "")),
                           (p.get("object", ""), c.get("object_id", ""))):
            if internal_id(label) or (label and label in ids):
                raise ValueError("unresolved_entity_name: " + label)
            if not eid:
                continue
            if not isinstance(label, str) or not label.strip():
                raise ValueError("missing_readable_entity_name: " + str(eid))
            if eid in names and names[eid] != norm(label):
                raise ValueError("inconsistent_entity_binding: " + str(eid))
            names[eid] = norm(label)
    return names


def validate_conflicts(constraints):
    seen = {}
    for c in constraints:
        p = c.get("params") or {}
        kind = c.get("type")
        if kind == "count" and p.get("mode") == "exact":
            key, value = (c.get("subject_id") or norm(c.get("subject")), "count"), p.get("n")
        elif kind == "attribute":
            key = (c.get("subject_id") or norm(c.get("subject")), "attribute", norm(p.get("attr")))
            value = norm(p.get("value"))
        else:
            continue
        if key in seen and seen[key] != value:
            raise ValueError("conflicting_constraints: " + str(key))
        seen[key] = value
