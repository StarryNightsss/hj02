"""Conservative source checks for explicit English spatial phrases, not scene inference."""
import re

from .entities import norm, number_equivalent
from .expand import RELATION_ALIASES


class SpatialSourceError(ValueError):
    def __init__(self, reason, **details):
        super().__init__("spatial_source_error: " + reason)
        self.details = {"code": "spatial_source_error", "reason": reason, **details}


def entity_mentions(prompt, entities):
    text = norm(prompt)
    tokens = list(re.finditer(r"[a-z]+(?:-[a-z]+)*", text))
    mentions = {}
    for entity in entities:
        names = {norm(entity["label"]), norm(entity["description"]), *entity.get("aliases", [])}
        for name in names:
            width = len(name.split())
            for i in range(len(tokens) - width + 1):
                start, end = tokens[i].start(), tokens[i + width - 1].end()
                candidate = text[start:end]
                if candidate == name or number_equivalent(candidate, name):
                    mentions.setdefault((start, end), set()).add(entity["entity_id"])
    # A full qualified description wins over a nested ambiguous bare noun.
    return [(a, b, ids) for (a, b), ids in mentions.items()
            if not any(c <= a and b <= d and (c, d) != (a, b) for c, d in mentions)]


def filter_spatial(prompt, constraints, entities, trace):
    text = norm(prompt)
    accepted, rejected, kept, covered = [], [], [], set()
    trace.update(accepted=accepted, rejected=rejected)
    mentions = entity_mentions(prompt, entities)
    pattern = r"\b(?:" + "|".join(re.escape(s) for s in sorted(RELATION_ALIASES, key=len, reverse=True)) + r")\b"
    phrases = []
    for match in re.finditer(pattern, text):
        phrase = match.group()
        # 'jumping over' belongs to the action requirement, not a new above atom.
        if phrase == "over" and re.search(
                r"\b(?:jump(?:s|ed|ing)?|leap(?:s|ed|ing)?|fly(?:ing)?|flew|run(?:s|ning)?|ran|hop(?:s|ped|ping)?|vault(?:s|ed|ing)?)\s*$",
                text[:match.start()]):
            continue
        left = [m for m in mentions if m[1] <= match.start()]
        right = [m for m in mentions if m[0] >= match.end()]
        if not left or not right:
            continue  # 'in motion', for example, need not be a spatial atom.
        subject = max(left, key=lambda m: m[1])
        reference = min(right, key=lambda m: m[0])
        if re.search(r"\b(?:not|never)\b", text[subject[1]:match.start()]):
            raise SpatialSourceError("unsupported_negated_relation", phrase=phrase)
        # Crossing sentence/clause boundaries is not a supported grounding rule.
        if re.search(r"[.;!?]", text[subject[1]:reference[0]]):
            continue
        if len(subject[2]) != 1 or len(reference[2]) != 1:
            raise SpatialSourceError("ambiguous_phrase_roles", phrase=phrase)
        phrases.append({"relation": RELATION_ALIASES[phrase], "subject_id": next(iter(subject[2])),
                        "reference_id": next(iter(reference[2])), "source_text": text[subject[0]:reference[1]],
                        "phrase": phrase})
    trace["phrases"] = phrases
    for row in constraints:
        if row.get("type") != "spatial":
            kept.append(row)
            continue
        relation = row["params"]["relation"]
        evidence = [p for p in phrases if p["relation"] == relation
                    and p["subject_id"] == row["subject_id"]
                    and p["reference_id"] == row["reference_id"]]
        if "source_text" in row:
            quote = row["source_text"]
            if not isinstance(quote, str) or not quote.strip() or quote not in prompt:
                raise SpatialSourceError("invalid_source_quote", constraint=row)
            if evidence and not any(p["source_text"] in norm(quote) for p in evidence):
                raise SpatialSourceError("source_quote_role_mismatch", constraint=row)
        if not evidence:
            # The prompt assigns no phrase with these roles: drop the extra constraint
            # instead of failing the whole task. A genuinely missing relation is still
            # caught by the uncovered-phrase check below.
            rejected.append({"constraint": row, "reason": "no_explicit_source_phrase"})
            continue
        kept.append(row)
        accepted.append({"constraint": row, "sources": evidence})
        covered.update((p["relation"], p["subject_id"], p["reference_id"]) for p in evidence)
    trace.update(accepted=accepted, rejected=rejected)
    missing = [p for p in phrases if (p["relation"], p["subject_id"], p["reference_id"]) not in covered]
    if missing:
        raise SpatialSourceError("missing_explicit_relation", sources=missing)
    return kept
