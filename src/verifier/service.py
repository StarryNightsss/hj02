"""Verification keeps the whole frozen task, including group dependencies."""

from ..core.retry import retry_call


class VerificationService:
    def __init__(self, judge, ledger=None):
        self.judge = judge
        self.ledger = ledger

    def verify(self, image, constraints, constraint_ids=None):
        constraints = tuple(constraints)
        known = {c.id for c in constraints}
        requested = known if constraint_ids is None else set(constraint_ids)
        if not requested or not requested <= known:
            raise ValueError("Verification requires nonempty known constraint IDs")

        def request():
            automatic = getattr(getattr(self.judge, "chat", None), "records_calls", False)
            if self.ledger is not None and not automatic:
                self.ledger.add_call()
            # Judge normalization needs counts, participant bindings, shared
            # evidence and cross-constraint checks even for a local inspection.
            return self.judge.verify(image, constraints)

        before_traces = len(getattr(self.judge, "traces", None) or [])
        verdicts = (request() if getattr(self.judge, "manages_retries", False)
                    else retry_call(request, stage="judge"))
        automatic = getattr(getattr(self.judge, "chat", None), "records_calls", False)
        traces = getattr(self.judge, "traces", None)
        if self.ledger is not None and not automatic and isinstance(traces, list) and len(traces) > before_traces:
            attempts = traces[-1].get("attempts", [])
            for _ in range(max(len(attempts) - 1, 0)):
                self.ledger.add_call()
        return [v for v in verdicts if v.constraint_id in requested]
