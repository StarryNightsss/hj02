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
