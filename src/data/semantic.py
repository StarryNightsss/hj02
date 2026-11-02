"""Offline semantic comparison, including bindings, roles and parameter values."""
import json


def semantic_signature(constraints):
    rows = []
    for c in constraints:
        row = c.to_dict() if hasattr(c, "to_dict") else c
        rows.append(json.dumps({k: row.get(k, "") for k in
                               ("type", "subject", "subject_id", "reference_id", "object_id", "params")},
                               sort_keys=True, ensure_ascii=False))
    return sorted(rows)


def compare_semantics(actual, expected):
    from collections import Counter
    actual, expected = Counter(semantic_signature(actual)), Counter(semantic_signature(expected))
    return {"matched": actual == expected, "missing": list((expected - actual).elements()),
            "extra": list((actual - expected).elements())}
