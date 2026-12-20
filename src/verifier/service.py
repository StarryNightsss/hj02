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
            before_traces = len(getattr(self.judge, "traces", None) or [])
            if self.ledger is not None and not automatic:
                self.ledger.add_call()
            # Judge normalization needs counts, participant bindings, shared
            # evidence and cross-constraint checks even for a local inspection.
            try:
                return self.judge.verify(image, constraints)
            finally:
                traces = getattr(self.judge, "traces", None)
                if self.ledger is not None and not automatic and isinstance(traces, list):
                    attempts = sum(len(t.get("attempts", [])) for t in traces[before_traces:])
                    for _ in range(max(attempts - 1, 0)):
                        self.ledger.add_call()

        verdicts = (request() if getattr(self.judge, "manages_retries", False)
                    else retry_call(request, stage="judge"))
        return [v for v in verdicts if v.constraint_id in requested]
