import json

from ..skills.registry import registry
from .state import State, Verdict
from .observation import validate_observation, issue_category
from ..core.provenance import redact
from copy import deepcopy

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
    text += "\n\n" + skill.ref("observation-protocol.md")
    return text + "\n\n约束列表：\n" + json.dumps(
        [c.to_dict() for c in constraints], ensure_ascii=False)


def _index(constraints):
    return {c.id: c for c in constraints}


def parse_output(out, constraints, require_grounding=False):
    """输出防御：漏条补 uncertain，非法值降级，多余条忽略，顺序对齐输入。"""
    known = _index(constraints)
    seen, verdicts = set(), []
    items = out.get("verdicts") if isinstance(out, dict) else []
    for item in (items if isinstance(items, list) else []):
        if not isinstance(item, dict):
            continue
        v = Verdict.from_dict(item)
        if v.constraint_id in seen:
            prior = next(x for x in verdicts if x.constraint_id == v.constraint_id)
            prior.state, prior.score, prior.observation_status = State.UNC, 0.5, "invalid"
            prior.issues.append("duplicate_verdict")
            continue
        if v.constraint_id not in known:
            continue
        seen.add(v.constraint_id)
        if v.observation.get("scope") == "shared":
            verdicts.append(v)
        else:
            verdicts.append(validate_observation(v, known[v.constraint_id], require_grounding))
    for v in verdicts:
        if v.observation.get("scope") != "shared" or v.issues:
            continue
        c = known[v.constraint_id]
        source = next((x for x in verdicts if x.constraint_id == v.observation.get("source_constraint_id")), None)
        source_c = known.get(source.constraint_id) if source else None
        entity = lambda row: ("id", row.subject_id) if row.subject_id else ("name", row.subject.strip().lower())
        if (not c.is_existence or not source or not source_c or source_c.type.value != "count"
                or not c.subject or entity(c) != entity(source_c)
                or source.observation_status != "validated" or source.issues
                or source.observation.get("scope") != "complete"):
            v.observation_status, v.state, v.score = "invalid", State.UNC, 0.5
            v.issues.append("invalid_shared_observation")
            continue
        v.observation = deepcopy(source.observation)
        v.observation["shared_from"] = source.constraint_id
        validate_observation(v, c, require_grounding)
    for c in constraints:
        if c.id not in seen:
            verdicts.append(Verdict(c.id, State.UNC, "验证器未返回该约束", 0.0, "",
                                    observation_status="invalid", issues=["missing_verdict"]))
    order = {c.id: i for i, c in enumerate(constraints)}
    _count_consistency(verdicts, known)
    _participant_consistency(verdicts, known)
    return sorted(verdicts, key=lambda v: order[v.constraint_id])


def _participant_consistency(verdicts, known):
    """Validate explicit inventory links; never claim a box proves pixel truth."""
    by_id = {v.constraint_id: v for v in verdicts}
    for v in verdicts:
        if v.observation_status != "validated":
            continue
        for participant in v.observation.get("participants", {}).values():
            if "count_source" not in participant and "instance_ids" not in participant:
                continue
            source_id = participant.get("count_source")
            source = by_id.get(source_id) if isinstance(source_id, str) else None
            source_c = known.get(source.constraint_id) if source else None
            ids = participant.get("instance_ids")
            if (not source or not source_c or source_c.type.value != "count"
                    or source.observation_status != "validated" or source.issues
                    or source.observation.get("scope") != "complete"
                    or participant.get("entity") != (source_c.subject_id or source_c.subject)
                    or not isinstance(ids, list) or not ids or not all(isinstance(i, str) for i in ids)
                    or len(set(ids)) != len(ids)
                    or not set(ids) <= {row["id"] for row in source.observation.get("instances", [])}):
                v.issues.append("invalid_participant_count_reference")
                v.state, v.score, v.observation_status = State.UNC, 0.5, "invalid"
                break


def _count_consistency(verdicts, known):
    groups = {}
    for v in verdicts:
        c = known[v.constraint_id]
        if c.type.value == "count" and c.subject and v.observation_status == "validated" and not v.issues:
            key = ("id", c.subject_id) if c.subject_id else ("name", c.subject.strip().lower())
            groups.setdefault(key, []).append(v)
    for rows in groups.values():
        totals = {v.observation["observed_count"] for v in rows
                  if v.observation.get("scope") == "complete" and not v.observation.get("ambiguous")}
        positive_witness = any(v.observation.get("scope") == "witness" for v in rows)
        if len(totals) > 1 or (0 in totals and positive_witness):
            for v in rows:
                v.observation_status, v.state, v.score = "invalid", State.UNC, 0.5
                v.issues.append("conflicting_entity_counts")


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
        self.traces = []

    def verify(self, image_ref, constraints):
        trace = {"image": redact(image_ref), "constraint_ids": [c.id for c in constraints],
                 "status": "running", "attempts": []}
        self.traces.append(trace)
        def request():
            attempt = {"status": "running"}
            trace["attempts"].append(attempt)
            try:
                out = self.chat.vision_json(build_prompt(constraints), image_ref)
            except Exception as exc:
                attempt.update(status="failed", error_type=type(exc).__name__)
                raise
            attempt.update(status="completed", response=redact(deepcopy(out)))
            return out
        try:
            verdicts = parse_output(_retry(request), constraints, require_grounding=True)
            trace.update(status="completed", verdicts=redact([v.to_dict() for v in verdicts]),
                         validation=[{"constraint_id": v.constraint_id, "category": issue_category(v),
                                      "issues": list(v.issues),
                                      "decision_source": v.observation.get("decision_source", "model_checks")}
                                     for v in verdicts])
            return verdicts
        except Exception as exc:
            trace.update(status="failed", error_type=type(exc).__name__)
            raise
