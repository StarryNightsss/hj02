"""Format repair is one bounded report retry, separate from network retries."""
from copy import deepcopy

import pytest

from src.core.ledger import Ledger
from src.core.report_repair import ReportError, parse_report
from src.data.constraints import Constraint, Type
from src.verifier.judge import VLMJudge
from src.verifier.service import VerificationService
from src.verifier.state import State
from tests.support import grounded_count_observation


def report(n=1):
    constraint = Constraint("c1", Type.COUNT, "two cats", "cat", {"mode": "exact", "n": 2}, "e1")
    observation = grounded_count_observation(constraint, n)
    observation["decision_mode"] = "observe"
    return constraint, {"verdicts": [{"constraint_id": "c1", "observation": observation}]}


class Responses:
    def __init__(self, *responses):
        self.responses = list(responses)
        self.calls = 0
        self.prompts = []

    def vision_json(self, prompt, image):
        self.prompts.append(prompt)
        response = self.responses[self.calls]
        self.calls += 1
        if isinstance(response, Exception):
            raise response
        return deepcopy(response)


@pytest.mark.parametrize("code", ["empty_response", "invalid_json", "invalid_report_structure",
                                  "invalid_tool_call", "incomplete_response"])
def test_report_failure_repaired_once_and_negative_judgment_preserved(code):
    constraint, valid = report()
    chat = Responses(ReportError(code, "bad report"), valid)
    judge, ledger = VLMJudge(chat, format_repair_retries=1), Ledger()
    verdicts = VerificationService(judge, ledger).verify("fake://image", [constraint])
    assert chat.calls == ledger.calls == 2 and ledger.exec == 0
    assert verdicts[0].state is State.VIO
    assert judge.traces[0]["format_repair_budget"] == {"limit": 1, "used": 1}
    assert code in chat.prompts[1]


def test_syntax_and_observation_errors_share_one_repair_budget():
    constraint, invalid = report()
    invalid["verdicts"][0]["observation"]["ambiguous"] = "not-a-bool"
    chat = Responses(ReportError("invalid_json", "bad JSON"), invalid)
    judge = VLMJudge(chat, format_repair_retries=1)
    verdict = judge.verify("fake://image", [constraint])[0]
    assert chat.calls == 2 and verdict.observation_status == "invalid"
    assert judge.traces[0]["format_repair_resolved"] is False


def test_second_syntax_failure_does_not_start_a_third_request():
    constraint, _ = report()
    chat = Responses(ReportError("invalid_json", "first"), ReportError("invalid_json", "second"))
    judge = VLMJudge(chat, format_repair_retries=1)
    with pytest.raises(ReportError):
        judge.verify("fake://image", [constraint])
    assert chat.calls == 2 and judge.traces[0]["status"] == "failed"


def test_repair_failure_keeps_original_usable_observations():
    constraint, valid = report()
    extra = Constraint("c2", Type.COUNT, "cat exists", "cat", {"mode": "exist", "n": 1}, "e1")
    chat = Responses(valid, ReportError("invalid_json", "broken repair"))
    judge = VLMJudge(chat, format_repair_retries=1)
    verdicts = judge.verify("fake://image", [constraint, extra])
    assert chat.calls == 2 and verdicts[0].state is State.VIO
    assert verdicts[1].state is State.UNC
    assert judge.traces[0]["format_repair_selected"] == "initial"
    assert judge.traces[0]["format_repair_error"]["detail"] == "broken repair"
    assert not any(c.get("kind") == "format_repair_retry" for c in verdicts[0].corrections)


@pytest.mark.parametrize("limit,refusal", [(0, False), (1, True)])
def test_disabled_repair_and_refusal_never_add_calls(limit, refusal):
    constraint, _ = report()
    chat = Responses(ReportError("refusal" if refusal else "invalid_json", "stopped", repairable=not refusal))
    judge = VLMJudge(chat, format_repair_retries=limit)
    with pytest.raises(ReportError):
        judge.verify("fake://image", [constraint])
    assert chat.calls == 1 and judge.traces[0]["format_repair_budget"]["used"] == 0


def test_complete_fence_and_double_encoding_are_local_only():
    import json
    _, valid = report()
    for text in ("```json\n" + json.dumps(valid) + "\n```", json.dumps(json.dumps(valid))):
        parsed, receipt = parse_report(text)
        assert parsed == valid and receipt["status"] == "repaired"


def test_interior_array_object_mixing_requires_model_repair():
    text = '{"verdicts":[{"constraint_id":"c1","observation":{},"c2":{}, {"constraint_id":"c3"}]} '
    with pytest.raises(ReportError, match="property name"):
        parse_report(text)


def test_network_retry_and_format_repair_have_separate_bounded_budgets(monkeypatch):
    monkeypatch.setattr("src.core.retry.time.sleep", lambda _: None)
    constraint, valid = report()
    chat = Responses(TimeoutError("offline"), ReportError("invalid_json", "bad report"), valid)
    judge, ledger = VLMJudge(chat, format_repair_retries=1), Ledger()
    VerificationService(judge, ledger).verify("fake://image", [constraint])
    assert chat.calls == ledger.calls == 3
    assert judge.traces[0]["format_repair_budget"]["used"] == 1


def test_unknown_observation_protocol_can_be_corrected_once():
    constraint, valid = report()
    invalid = deepcopy(valid)
    invalid["verdicts"][0]["observation"]["protocol"] = "unknown"
    chat = Responses(invalid, valid)
    verdict = VLMJudge(chat, format_repair_retries=1).verify("fake://image", [constraint])[0]
    assert chat.calls == 2 and verdict.state is State.VIO


@pytest.mark.parametrize("text,code", [
    ('{"verdicts":[],"verdicts":[]}', "duplicate_json_key"),
    ('{"verdicts":[{"constraint_id":"c1","observation":{"score":NaN}}]}', "invalid_json_constant"),
    ('{"verdicts":{}}', "invalid_report_structure"),
    ('{"verdicts":[]}', "invalid_report_structure"),
    ('[]', "invalid_report_structure"),
])
def test_invalid_json_values_are_not_silently_discarded(text, code):
    with pytest.raises(ReportError) as error:
        parse_report(text)
    assert error.value.code == code
