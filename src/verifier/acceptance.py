"""所有管线共用的严格验收与最终候选引用，不调用模型。"""

from dataclasses import asdict, dataclass


def _field(item, key):
    return item.get(key) if isinstance(item, dict) else getattr(item, key, None)


@dataclass(frozen=True)
class Acceptance:
    complete: bool
    accepted: bool
    reason: str

    def to_dict(self):
        return asdict(self)


def assess(constraints, verdicts):
    constraints, verdicts = list(constraints or ()), list(verdicts or ())
    ids = [_field(c, "id") for c in constraints]
    returned = [_field(v, "constraint_id") for v in verdicts]
    if not ids:
        return Acceptance(False, False, "empty_constraints")
    if any(not isinstance(cid, str) or not cid for cid in ids + returned):
        return Acceptance(False, False, "invalid_id")
    if len(set(ids)) != len(ids):
        return Acceptance(False, False, "duplicate_constraint_id")
    if len(set(returned)) != len(returned):
        return Acceptance(False, False, "duplicate_verdict_id")
    if len(ids) != len(returned) or set(ids) != set(returned):
        return Acceptance(False, False, "verdict_id_mismatch")
    states = [getattr(_field(v, "state"), "value", _field(v, "state")) for v in verdicts]
    if any(s not in ("satisfied", "violated", "uncertain") for s in states):
        return Acceptance(False, False, "invalid_state")
    ok = all(s == "satisfied" for s in states)
    return Acceptance(True, ok, "accepted" if ok else "not_satisfied")


def final_selection(constraints, rounds, image):
    """最终图必须对应保存的已判定候选；重复图片采用最新记录。"""
    for index in range(len(rounds) - 1, -1, -1):
        row = rounds[index]
        if image and row.get("image") == image:
            verdicts = row.get("verdicts") or []
            result = assess(constraints, verdicts)
            if row.get("verified") is False:
                result = Acceptance(False, False, "candidate_unverified")
            return {"selected_round_id": row.get("round_id", f"round_{index}"),
                    "final_verdicts": verdicts, "accepted": result.accepted,
                    "final_validation": result.to_dict()}
    return {"selected_round_id": None, "final_verdicts": [], "accepted": False,
            "final_validation": Acceptance(False, False, "final_image_not_found").to_dict()}
