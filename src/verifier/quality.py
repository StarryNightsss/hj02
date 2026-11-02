"""Optional, separately budgeted image quality review. Never changes task acceptance."""
from copy import deepcopy

DIMENSIONS = ("instance_integrity", "structural_coherence", "artifacts", "clarity")
PROTOCOL = "quality-v1"


def parse_quality(value):
    checks = value.get("checks") if isinstance(value, dict) else None
    if not isinstance(checks, dict) or set(checks) != set(DIMENSIONS):
        return {"status": "uncertain", "protocol": PROTOCOL, "reason": "incomplete_checks"}
    clean = {}
    for key in DIMENSIONS:
        row = checks[key]
        if (not isinstance(row, dict) or row.get("state") not in ("pass", "fail", "uncertain")
                or not isinstance(row.get("evidence"), str) or not row["evidence"].strip()):
            return {"status": "uncertain", "protocol": PROTOCOL, "reason": "invalid_check"}
        clean[key] = {"state": row["state"], "evidence": row["evidence"]}
    return {"status": "evaluated", "protocol": PROTOCOL, "checks": clean}


def quality_key(value):
    if value.get("status") != "evaluated" or parse_quality(value).get("status") != "evaluated":
        return None
    states = [value["checks"][k]["state"] for k in DIMENSIONS]
    return (-states.count("fail"), -states.count("uncertain"))


class QualityReviewer:
    def __init__(self, chat, ledger, enabled=False, max_calls=0):
        if type(max_calls) is not int or max_calls < 0:
            raise ValueError("quality.max_calls must be a nonnegative integer")
        if type(enabled) is not bool:
            raise ValueError("quality.enabled must be boolean")
        self.chat, self.ledger = chat, ledger
        self.enabled, self.max_calls = enabled, max_calls
        self.calls, self.cache = 0, {}

    def review(self, image):
        if image in self.cache:
            return deepcopy(self.cache[image])
        if not self.enabled or self.calls >= self.max_calls or self.chat is None:
            return {"status": "not_evaluated", "reason": "disabled" if not self.enabled else "budget_or_client_unavailable"}
        from ..skills.registry import registry
        prompt = registry().get("verify", "quality").body
        self.calls += 1  # Failed requests also consume the independent allowance; no retry.
        self.ledger.record("quality_started", image=image, attempt=self.calls, limit=self.max_calls)
        if not getattr(self.chat, "records_calls", False):
            self.ledger.add_call()
        try:
            result = parse_quality(self.chat.vision_json(prompt, image))
        except Exception as exc:
            result = {"status": "error", "reason": str(exc)}
        result["protocol"] = PROTOCOL
        self.cache[image] = result
        self.ledger.record("quality_finished", image=image, result=result, attempts=self.calls)
        return deepcopy(result)
