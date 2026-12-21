"""Per-constraint majority vote over several vision judges.

Each member runs the normal VLMJudge protocol (same skill prompt, same
format-repair policy). A member that fails is an abstention for that round.
A constraint is adopted only when a strict majority of the valid casts agrees
and the winning state is not 'uncertain' (at least two votes). Ties, 3-way
splits, lone votes and uncertain majorities trigger a full re-vote of all
members; voting repeats until every constraint is decided or
max_vote_rounds is exhausted. A tie after the last round is resolved by the
pooled vote of all rounds (most-voted non-uncertain state; an exact tie goes
to violated), so the ensemble never emits 'uncertain' because voting failed.
Only when every member fails in a round does verification raise.
Re-vote rounds (second and later) temporarily set each member chat's
temperature to revote_temperature (default 0.7) and restore the originals
afterwards, so a deterministic temperature-0 first round can still break ties.
The observation (counts, boxes, checks) is copied from the first member (in
configuration order) that agrees with the winning state. All members of a
round are called concurrently (ThreadPoolExecutor); trace order stays the
configuration order.
"""

from collections import Counter
from copy import deepcopy

from concurrent.futures import ThreadPoolExecutor

from ..core.llm import build_chat_from_spec
from ..core.provenance import redact
from .judge import VLMJudge, redact_response
from .state import State, Verdict


def _state_of(verdict):
    state = verdict.state
    return state.value if isinstance(state, State) else str(state)


def _majority(counts, total):
    """Return the winning non-uncertain state, or None if not decided."""
    if total < 2 or not counts:
        return None
    state, count = counts.most_common(1)[0]
    if state == State.UNC.value or count * 2 <= total:
        return None
    return state


def _fallback(counts):
    """Final tie-break after the last vote round: never uncertain."""
    candidates = {s: n for s, n in counts.items() if s != State.UNC.value}
    if not candidates:
        return State.VIO.value
    best = max(candidates.values())
    leaders = [s for s, n in candidates.items() if n == best]
    return leaders[0] if len(leaders) == 1 else State.VIO.value


class EnsembleJudge:
    manages_retries = True

    def __init__(self, members, labels=None, max_vote_rounds=3, revote_temperature=0.7):
        if not members:
            raise ValueError("EnsembleJudge requires at least one member")
        if type(max_vote_rounds) is not int or max_vote_rounds < 1:
            raise ValueError("max_vote_rounds must be a positive integer")
        if revote_temperature is not None and (
                isinstance(revote_temperature, bool) or not isinstance(revote_temperature, (int, float))
                or revote_temperature < 0):
            raise ValueError("revote_temperature must be None or a non-negative number")
        self.members = list(members)
        self.labels = list(labels) if labels else [f"judge_{i}" for i in range(len(self.members))]
        if len(self.labels) != len(self.members):
            raise ValueError("labels and members must have the same length")
        self.max_vote_rounds = max_vote_rounds
        self.revote_temperature = revote_temperature
        self.traces = []

    @property
    def chat(self):
        # VerificationService keys automatic call accounting off judge.chat;
        # member chats charge their own ledger entries (after bind_ledger).
        return getattr(self.members[0], "chat", None)

    def bind_ledger(self, ledger):
        for judge in self.members:
            chat = getattr(judge, "chat", None)
            if chat is not None and hasattr(chat, "ledger"):
                chat.ledger = ledger

    def verify(self, image_ref, constraints):
        trace = {"image": redact(image_ref), "constraint_ids": [c.id for c in constraints],
                 "status": "running", "vote": "majority", "judges": [], "rounds": []}
        self.traces.append(trace)
        resolved = {}
        pooled = {c.id: Counter() for c in constraints}
        seen = {c.id: [] for c in constraints}
        originals = []
        for judge in self.members:
            chat = getattr(judge, "chat", None)
            originals.append(getattr(chat, "temperature", None) if chat is not None else None)

        def set_temperature(value):
            for judge in self.members:
                chat = getattr(judge, "chat", None)
                if chat is not None and hasattr(chat, "temperature"):
                    chat.temperature = value

        pool = ThreadPoolExecutor(max_workers=len(self.members))
        try:
            for round_no in range(1, self.max_vote_rounds + 1):
                if round_no > 1 and self.revote_temperature is not None:
                    set_temperature(self.revote_temperature)

                def ask(index):
                    judge = self.members[index]
                    before = len(getattr(judge, "traces", []) or [])
                    try:
                        verdicts = judge.verify(image_ref, constraints)
                    except Exception as exc:
                        return index, "failed", exc, before
                    return index, "completed", verdicts, before

                outcomes = list(pool.map(ask, range(len(self.members))))
                returns = []
                for index, status, payload, before in outcomes:
                    label = self.labels[index]
                    judge = self.members[index]
                    if status == "failed":
                        trace["judges"].append({
                            "judge": label, "round": round_no, "status": "failed",
                            "error_type": type(payload).__name__,
                            "trace": deepcopy((getattr(judge, "traces", []) or [])[before:])})
                        continue
                    trace["judges"].append({
                        "judge": label, "round": round_no, "status": "completed",
                        "verdicts": redact_response([v.to_dict() for v in payload]),
                        "trace": deepcopy((getattr(judge, "traces", []) or [])[before:])})
                    returns.append(payload)
                if not returns:
                    trace["status"] = "failed"
                    raise RuntimeError("all judges failed")
                for constraint in constraints:
                    votes = [v for group in returns for v in group if v.constraint_id == constraint.id]
                    counts = Counter(_state_of(v) for v in votes)
                    pooled[constraint.id].update(counts)
                    seen[constraint.id].extend(votes)
                    if constraint.id in resolved:
                        continue
                    winner = _majority(counts, len(votes))
                    if winner is not None:
                        chosen = next((v for v in votes if _state_of(v) == winner), None)
                        resolved[constraint.id] = (winner, chosen, dict(counts))
                trace["rounds"].append({
                    "round": round_no,
                    "temperature": (self.revote_temperature if round_no > 1 and self.revote_temperature is not None
                                    else originals[0]),
                    "resolved": sorted(resolved)})
                if len(resolved) == len(constraints):
                    break
        finally:
            pool.shutdown(wait=True)
            for judge, temp in zip(self.members, originals):
                chat = getattr(judge, "chat", None)
                if chat is not None and temp is not None:
                    chat.temperature = temp

        verdicts = []
        votes_view = {}
        for constraint in constraints:
            hit = resolved.get(constraint.id)
            if hit is None:
                state = _fallback(pooled[constraint.id])
                chosen = next((v for v in seen[constraint.id] if _state_of(v) == state), None)
                counts = dict(pooled[constraint.id])
                resolved_by = "pooled_fallback"
            else:
                state, chosen, counts = hit
                resolved_by = "majority"
            if chosen is None:
                verdict = Verdict(constraint.id, State(state), observation={},
                                  observation_status="legacy", score=1.0 if state == State.SAT.value else 0.0)
            else:
                data = chosen.to_dict()
                data["state"] = state
                if state == State.UNC.value:
                    data["score"] = 0.5
                verdict = Verdict.from_dict(data)
            verdict.corrections.append({"kind": "majority_vote", "votes": counts,
                                        "winning_state": state, "resolved_by": resolved_by})
            verdicts.append(verdict)
            votes_view[constraint.id] = {"votes": counts, "selected": state,
                                         "resolved_by": resolved_by}
        trace.update(status="completed", votes=votes_view,
                     verdicts=redact_response([v.to_dict() for v in verdicts]))
        return verdicts


def build_judge(cfg, primary_chat):
    """Single judge unless judge.extra_judges is configured; then majority vote."""
    retries = cfg.judge.get("format_repair_retries", 0)
    note = cfg.judge.get("prompt_note", "")
    extras = cfg.judge.get("extra_judges") or []
    if not extras:
        return VLMJudge(primary_chat, format_repair_retries=retries, prompt_note=note)
    if not isinstance(extras, list):
        raise ValueError("judge.extra_judges must be a list")
    members = [VLMJudge(primary_chat, format_repair_retries=retries, prompt_note=note)]
    labels = [f"{cfg.judge.get('provider')}:{cfg.judge.get('model')}"]
    for spec in extras:
        if not isinstance(spec, dict) or not spec.get("model"):
            raise ValueError("each judge.extra_judges entry requires provider and model")
        members.append(VLMJudge(build_chat_from_spec(dict(spec)), format_repair_retries=retries,
                                prompt_note=spec.get("prompt_note", "")))
        labels.append(f"{spec.get('provider', 'dashscope')}:{spec.get('model')}")
    return EnsembleJudge(members, labels, max_vote_rounds=int(cfg.judge.get("max_vote_rounds", 3)),
                         revote_temperature=cfg.judge.get("revote_temperature", 0.7))
