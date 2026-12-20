"""Keep source-backed action particles through canonical-name/text rebuilding."""
import re

from .entities import norm
from .spatial import entity_mentions

RELATIONS = {"over", "at", "after", "with", "on", "into", "across", "through", "toward", "towards", "to", "from", "around", "under"}


def preserve_action(prompt, row, entities, changes):
    params = row["params"]
    words = norm(params.get("action")).split()
    if not words:
        raise ValueError("missing_action_verb")
    verb = words[0]
    explicit = params.get("action_relation")
    if len(words) > 1:
        if len(words) != 2 or words[1] not in RELATIONS or (explicit and explicit != words[1]):
            raise ValueError("unsupported_or_conflicting_action_phrase")
        explicit = words[1]
    if explicit is not None and explicit not in RELATIONS:
        # A spatial preposition offered as an action particle: drop the particle,
        # keep the verb; the spatial relation is captured by the spatial stage.
        changes.append({"subject_id": row.get("subject_id"), "before": explicit,
                        "after": None, "reason": "unsupported_action_relation"})
        explicit = None
    forms = {verb, verb + "s", verb + "ed", verb + "ing", verb[:-1] + "ing" if verb.endswith("e") else verb + "ing"}
    forms.update({"run": {"running", "ran"}, "swim": {"swimming", "swam"}, "fly": {"flying", "flew"}}.get(verb, set()))
    text, mentions, candidates = norm(prompt), entity_mentions(prompt, entities), []
    for match in re.finditer(r"\b(?:" + "|".join(re.escape(v) for v in forms) + r")\b", text):
        left = [m for m in mentions if m[1] <= match.start()]
        right = [m for m in mentions if m[0] >= match.end()]
        if not left:
            continue
        subject = max(left, key=lambda m: m[1])
        if subject[2] != {row.get("subject_id")}:
            continue
        if re.search(r"[.;!?]|\b(?:not|never)\b", text[subject[1]:match.start()]):
            continue
        particle = re.match(r"\s+(\w+)\b", text[match.end():])
        relation = particle[1] if particle and particle[1] in RELATIONS else None
        reference = min(right, key=lambda m: m[0]) if right else None
        obj = params.get("object")
        if obj and (not reference or reference[2] != {row.get("object_id")}):
            continue
        if relation and not obj:
            raise ValueError("action_object_missing_from_source")
        end = reference[1] if obj else match.end()
        if re.search(r"[.;!?]", text[match.end():end]):
            continue
        candidates.append((relation, text[subject[0]:end]))
    relations = {r for r, _ in candidates}
    if len(relations) > 1:
        raise ValueError("ambiguous_action_relation")
    if candidates:
        relation, source = candidates[0]
        if explicit and explicit != relation:
            raise ValueError("action_relation_source_mismatch")
        before = params.get("action_relation")
        params["action"], params["action_relation"] = verb, relation
        params["action_source"] = source
        changes.append({"subject_id": row.get("subject_id"), "before": before,
                        "after": relation, "reason": "source_action_phrase", "source_text": source})
        row.pop("text", None)
    elif explicit:
        # Do not trust a particle that cannot be tied to the source roles.
        raise ValueError("unverified_action_relation")
