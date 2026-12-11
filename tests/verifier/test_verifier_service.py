import pytest
from src.agent.tools import build_tools
from src.data.constraints import Constraint, Type
from src.verifier.judge import VLMJudge
from src.verifier.service import VerificationService
from src.verifier.state import State
from tests.fakes import FakeGenerator
from tests.support import grounded_count_observation, grounded_anchor


def test_inspect_keeps_group_count_requirements():
    count = Constraint("count", Type.COUNT, "two rabbits", "rabbit", {"mode": "exact", "n": 2}, "e1")
    action = Constraint("action", Type.ACTION, "rabbits jump", "rabbit", {"action": "jump", "object": ""}, "e1")
    class Vision:
        def vision_json(self, text, image):
            obs = grounded_count_observation(count, 2)
            obs["decision_mode"] = "observe"
            return {"verdicts": [
                {"constraint_id": "count", "observation": obs},
                {"constraint_id": "action", "state": "satisfied", "observation": {
                    "protocol": "grounded-v2",
                    "participants": {"subject": grounded_anchor("e1", [.1, .1, .8, .8])},
                    "checks": [
                        {"key": "roles", "state": "supported", "evidence": "rabbit identified", "basis": ["identity"], "anchors": ["subject"]},
                        {"key": "pose", "state": "supported", "evidence": "visible airborne rabbit", "basis": ["visible_pose"], "anchors": ["subject"]},
                    ],
                }},
            ]}
    judge = VLMJudge(Vision())
    full = judge.verify("fake://image", [count, action])[-1]
    assert full.state is State.UNC and "missing_action_member_checks" in full.issues
    tools = build_tools({"gen": FakeGenerator(), "judge": judge, "constraints": lambda: [count, action]})
    partial = tools["inspect"].run(image="fake://image", constraint_ids=["action"])["verdicts"][0]
    assert partial["state"] == full.state.value, partial


def test_unknown_local_id_fails_before_judge_call():
    class Judge:
        def verify(self, *args):
            raise AssertionError("Must reject unknown IDs before issuing a request")
    with pytest.raises(ValueError):
        VerificationService(Judge()).verify("image", [Constraint("c1", Type.COUNT, "cat")], ["missing"])


def test_format_repair_retries_report_error_once_and_bills_judge_call():
    from src.core.ledger import Ledger
    c = Constraint("c1", Type.ATTRIBUTE, "brown cow", "cow", {"attr": "color", "value": "brown"}, "e1")
    class Vision:
        def __init__(self):
            self.calls = 0
        def vision_json(self, text, image):
            self.calls += 1
            if self.calls == 1:
                return {"verdicts": [{"constraint_id": "c1", "observation": {
                    "protocol": "grounded-v2",
                    "participants": {"subject": grounded_anchor("e1", [100, 200, 400, 800])},
                    "checks": [{"key": "property", "state": "supported", "evidence": "brown cow", "basis": ["visible_property"], "anchors": ["subject"]}],
                }}]}
            assert "invalid_or_unknown_anchor_box" in text
            return {"verdicts": [{"constraint_id": "c1", "observation": {
                "protocol": "grounded-v2",
                "participants": {"subject": grounded_anchor("e1", [.1, .2, .4, .8])},
                "checks": [{"key": "property", "state": "supported", "evidence": "brown cow", "basis": ["visible_property"], "anchors": ["subject"]}],
            }}]}
    vision = Vision()
    ledger = Ledger()
    judge = VLMJudge(vision, format_repair_retries=1)
    verdicts = VerificationService(judge, ledger).verify("fake://image", [c])
    assert vision.calls == 2
    assert ledger.calls == 2 and ledger.exec == 0
    assert verdicts[0].state is State.SAT
    assert any(row.get("kind") == "format_repair_retry" and row.get("attempt") == 2 for row in verdicts[0].corrections)
    assert judge.traces[-1]["format_repair_attempted"] is True
    assert judge.traces[-1]["format_repair_resolved"] is True
    assert judge.traces[-1]["format_repair_selected"] == "format_repair"


def test_format_repair_never_retries_evidence_conflict_or_visual_uncertainty():
    c = Constraint("c1", Type.ATTRIBUTE, "brown cow", "cow", {"attr": "color", "value": "brown"}, "e1")
    class ConflictVision:
        calls = 0
        def vision_json(self, text, image):
            self.calls += 1
            return {"verdicts": [{"constraint_id": "c1", "observation": {
                "protocol": "grounded-v2",
                "participants": {"subject": grounded_anchor("e1", [.1, .2, .4, .8])},
                "checks": [{"key": "property", "state": "supported", "evidence": "property is contradicted", "basis": ["visible_property"], "anchors": ["subject"]}],
            }}]}
    vision = ConflictVision()
    verdicts = VLMJudge(vision, format_repair_retries=1).verify("fake://image", [c])
    assert vision.calls == 1
    assert verdicts[0].state is State.UNC and "check_evidence_conflict" in verdicts[0].issues


def test_format_repair_keeps_initial_when_retry_does_not_improve():
    c = Constraint("c1", Type.ATTRIBUTE, "brown cow", "cow", {"attr": "color", "value": "brown"}, "e1")
    class BrokenVision:
        calls = 0
        def vision_json(self, text, image):
            self.calls += 1
            return {"verdicts": [{"constraint_id": "c1", "observation": {
                "protocol": "grounded-v2",
                "participants": {"subject": grounded_anchor("e1", [100, 200, 400, 800])},
                "checks": [{"key": "property", "state": "supported", "evidence": "brown cow", "basis": ["visible_property"], "anchors": ["subject"]}],
            }}]}
    vision = BrokenVision()
    judge = VLMJudge(vision, format_repair_retries=1)
    verdicts = judge.verify("fake://image", [c])
    assert vision.calls == 2
    assert verdicts[0].state is State.UNC
    assert judge.traces[-1]["format_repair_attempted"] is True
    assert judge.traces[-1]["format_repair_resolved"] is False
    assert judge.traces[-1]["format_repair_selected"] == "initial"
