"""Per-constraint majority vote over several vision judges.

Each member runs the normal VLMJudge protocol (same skill prompt, same
format-repair policy). A member that fails is an abstention: its missing
verdicts never become 'satisfied'. A constraint is adopted only when a strict
majority of the casts that constraint a state agrees (at least two votes);
ties, 3-way splits and lone surviving votes fall back to uncertain.
The observation (counts, boxes, checks) is copied from the first member (in
configuration order) that agrees with the winning state, so ranking keeps one
concrete auditable observation instead of a synthesized one.
"""

from collections import Counter
from copy import deepcopy

from ..core.llm import build_chat_from_spec
from ..core.provenance import redact
from .judge import VLMJudge, redact_response
from .state import State, Verdict


def _state_of(verdict):
    state = verdict.state
    return state.value if isinstance(state, State) else str(state)


class EnsembleJudge:
    manages_retries = True

    def __init__(self, members, labels=None):
        if not members:
            raise ValueError("EnsembleJudge requires at least one member")
        self.members = list(members)
        self.labels = list(labels) if labels else [f"judge_{i}" for i in range(len(self.members))]
        if len(self.labels) != len(self.members):
            raise ValueError("labels and members must have the same length")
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
                 "status": "running", "vote": "majority", "judges": []}
        self.traces.append(trace)
        returns = []
        for label, judge in zip(self.labels, self.members):
            before = len(getattr(judge, "traces", []) or [])
            try:
                verdicts = judge.verify(image_ref, constraints)
            except Exception as exc:
                trace["judges"].append({
                    "judge": label, "status": "failed", "error_type": type(exc).__name__,
                    "trace": deepcopy((getattr(judge, "traces", []) or [])[before:])})
                continue
            trace["judges"].append({
                "judge": label, "status": "completed",
                "verdicts": redact_response([v.to_dict() for v in verdicts]),
                "trace": deepcopy((getattr(judge, "traces", []) or [])[before:])})
            returns.append(verdicts)
        if not returns:
            trace["status"] = "failed"
            raise RuntimeError("all judges failed")

        verdicts = []
        votes_view = {}
        for constraint in constraints:
            votes = [v for group in returns for v in group if v.constraint_id == constraint.id]
            counts = Counter(_state_of(v) for v in votes)
            winner = None
            if len(votes) >= 2:
                state, count = counts.most_common(1)[0]
                if count * 2 > len(votes):
                    winner = state
            chosen = next((v for v in votes if _state_of(v) == winner), None) if winner else None
            if chosen is None:
                chosen = votes[0] if votes else None
                state = State.UNC.value
            else:
                state = winner
            if chosen is None:
                verdict = Verdict(constraint.id, State.UNC, observation={},
                                  observation_status="legacy", score=0.5)
            else:
                data = chosen.to_dict()
                data["state"] = state
                if winner is None:
                    data["score"] = 0.5
                verdict = Verdict.from_dict(data)
            verdict.corrections.append({"kind": "majority_vote", "votes": dict(counts),
                                        "winning_state": winner or "uncertain"})
            verdicts.append(verdict)
            votes_view[constraint.id] = {"votes": dict(counts), "selected": state}
        trace.update(status="completed", votes=votes_view,
                     verdicts=redact_response([v.to_dict() for v in verdicts]))
        return verdicts


def build_judge(cfg, primary_chat):
    """Single judge unless judge.extra_judges is configured; then majority vote."""
    retries = cfg.judge.get("format_repair_retries", 0)
    extras = cfg.judge.get("extra_judges") or []
    if not extras:
        return VLMJudge(primary_chat, format_repair_retries=retries)
    if not isinstance(extras, list):
        raise ValueError("judge.extra_judges must be a list")
    members = [VLMJudge(primary_chat, format_repair_retries=retries)]
    labels = [f"{cfg.judge.get('provider')}:{cfg.judge.get('model')}"]
    for spec in extras:
        if not isinstance(spec, dict) or not spec.get("model"):
            raise ValueError("each judge.extra_judges entry requires provider and model")
        members.append(VLMJudge(build_chat_from_spec(dict(spec)), format_repair_retries=retries))
        labels.append(f"{spec.get('provider', 'dashscope')}:{spec.get('model')}")
    return EnsembleJudge(members, labels)
