"""Majority vote across vision judges: aggregation rules and config wiring."""
import pytest

from src.core.config import Cfg
from src.core.llm import build_chat
from src.verifier.ensemble import EnsembleJudge, build_judge
from src.verifier.judge import VLMJudge
from src.verifier.state import State, Verdict
from tests.support import one_count_constraint_list


class FakeMember:
    def __init__(self, verdicts, fail=False):
        self._verdicts = verdicts
        self._fail = fail
        self.traces = []

    def verify(self, image, constraints):
        self.traces.append({"image": image, "status": "failed" if self._fail else "completed"})
        if self._fail:
            raise RuntimeError("judge down")
        return [Verdict(v.constraint_id, v.state, observation=dict(v.observation)) for v in self._verdicts]


class ChatStub:
    def __init__(self, temperature=0):
        self.temperature = temperature


class SequenceMember:
    def __init__(self, states, chat=None):
        self._states = list(states)
        self.chat = chat
        self.calls = 0
        self.traces = []
        self.temps = []

    def verify(self, image, constraints):
        self.traces.append({"image": image, "status": "completed"})
        self.temps.append(getattr(self.chat, "temperature", None))
        state = self._states[min(self.calls, len(self._states) - 1)]
        self.calls += 1
        if state == "fail":
            raise RuntimeError("judge down")
        return [Verdict(c.id, State(state)) for c in constraints]


def test_majority_vote_picks_winning_state_and_first_observation():
    judge = EnsembleJudge([
        FakeMember([Verdict("c1", State.SAT, observation={"observed_count": 1})]),
        FakeMember([Verdict("c1", State.SAT, observation={"observed_count": 2})]),
        FakeMember([Verdict("c1", State.VIO, observation={"observed_count": 5})]),
    ], ["qwen", "doubao", "zhipu"])
    out = judge.verify("img", one_count_constraint_list())
    assert out[0].state is State.SAT
    assert out[0].observation == {"observed_count": 1}
    assert out[0].corrections[-1]["kind"] == "majority_vote"
    assert judge.traces[-1]["votes"]["c1"] == {"votes": {"satisfied": 2, "violated": 1},
                                               "selected": "satisfied", "resolved_by": "majority"}


def test_three_way_split_revotes_until_majority():
    judge = EnsembleJudge([
        SequenceMember([State.SAT, State.SAT]),
        SequenceMember([State.VIO, State.SAT]),
        SequenceMember([State.UNC, State.VIO]),
    ], max_vote_rounds=3)
    out = judge.verify("img", one_count_constraint_list())
    assert out[0].state is State.SAT
    assert len(judge.traces[-1]["rounds"]) == 2
    assert judge.traces[-1]["votes"]["c1"]["resolved_by"] == "majority"


def test_uncertain_majority_revotes_until_decisive():
    judge = EnsembleJudge([
        SequenceMember([State.UNC, State.SAT]),
        SequenceMember([State.UNC, State.SAT]),
        SequenceMember([State.SAT, State.VIO]),
    ], max_vote_rounds=3)
    out = judge.verify("img", one_count_constraint_list())
    assert out[0].state is State.SAT
    assert len(judge.traces[-1]["rounds"]) == 2


def test_failed_judge_is_retried_in_the_next_round():
    judge = EnsembleJudge([
        SequenceMember([State.SAT, State.SAT]),
        SequenceMember([State.VIO, State.VIO]),
        SequenceMember(["fail", State.VIO]),
    ], max_vote_rounds=3)
    out = judge.verify("img", one_count_constraint_list())
    assert out[0].state is State.VIO
    assert len(judge.traces[-1]["rounds"]) == 2


def test_revote_uses_revote_temperature_and_restores():
    members = [
        SequenceMember([State.SAT, State.SAT], chat=ChatStub(0)),
        SequenceMember([State.VIO, State.SAT], chat=ChatStub(0)),
        SequenceMember([State.UNC, State.VIO], chat=ChatStub(0)),
    ]
    judge = EnsembleJudge(members, max_vote_rounds=3, revote_temperature=0.7)
    out = judge.verify("img", one_count_constraint_list())
    assert out[0].state is State.SAT
    assert members[0].temps == [0, 0.7]
    assert [m.chat.temperature for m in members] == [0, 0, 0]
    assert [r["temperature"] for r in judge.traces[-1]["rounds"]] == [0, 0.7]


def test_persistent_tie_after_last_round_falls_back_to_violated():
    judge = EnsembleJudge([
        FakeMember([Verdict("c1", State.SAT)]),
        FakeMember([Verdict("c1", State.VIO)]),
    ], max_vote_rounds=2)
    out = judge.verify("img", one_count_constraint_list())
    assert out[0].state is State.VIO
    assert len(judge.traces[-1]["rounds"]) == 2
    assert judge.traces[-1]["votes"]["c1"]["resolved_by"] == "pooled_fallback"


def test_lone_surviving_vote_repeats_then_falls_back():
    judge = EnsembleJudge([
        FakeMember([Verdict("c1", State.SAT)]),
        FakeMember([], fail=True),
        FakeMember([], fail=True),
    ], max_vote_rounds=2)
    out = judge.verify("img", one_count_constraint_list())
    assert out[0].state is State.SAT
    assert len(judge.traces[-1]["rounds"]) == 2


def test_failed_judge_abstains_and_remaining_majority_decides():
    judge = EnsembleJudge([
        FakeMember([Verdict("c1", State.SAT)]),
        FakeMember([Verdict("c1", State.SAT)]),
        FakeMember([], fail=True),
    ])
    out = judge.verify("img", one_count_constraint_list())
    assert out[0].state is State.SAT
    assert judge.traces[-1]["judges"][2]["status"] == "failed"


def test_all_judges_fail_raises():
    judge = EnsembleJudge([FakeMember([], fail=True), FakeMember([], fail=True)])
    with pytest.raises(RuntimeError, match="all judges failed"):
        judge.verify("img", one_count_constraint_list())


def test_judges_run_concurrently_within_a_round():
    import threading
    barrier = threading.Barrier(3, timeout=5)

    class BarrierMember(FakeMember):
        def verify(self, image, constraints):
            barrier.wait()
            return super().verify(image, constraints)

    judge = EnsembleJudge([
        BarrierMember([Verdict("c1", State.SAT)]),
        BarrierMember([Verdict("c1", State.SAT)]),
        BarrierMember([Verdict("c1", State.VIO)]),
    ])
    out = judge.verify("img", one_count_constraint_list())
    assert out[0].state is State.SAT


def test_build_judge_without_extra_is_single(monkeypatch):
    monkeypatch.setenv("DASHSCOPE_API_KEY", "dash")
    cfg = Cfg({"judge": {"provider": "dashscope", "model": "qwen3-vl-plus", "temperature": 0,
                         "format_repair_retries": 1}})
    assert isinstance(build_judge(cfg, build_chat(cfg)), VLMJudge)


def test_build_judge_with_extra_is_ensemble(monkeypatch):
    monkeypatch.setenv("DASHSCOPE_API_KEY", "dash")
    monkeypatch.setenv("VOLC_ARK_API_KEY", "volc")
    monkeypatch.setenv("ZHIPU_API_KEY", "zhipu")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "deepseek")
    cfg = Cfg({"judge": {
        "provider": "dashscope", "model": "qwen3-vl-plus", "temperature": 0,
        "format_repair_retries": 1, "max_vote_rounds": 4, "revote_temperature": 0.5,
        "extra_judges": [
            {"provider": "volcengine", "model": "doubao-seed-1-6-vision-250815"},
            {"provider": "zhipu", "model": "glm-4.6v-flash", "thinking": "disabled",
             "supports_json_mode": False},
            {"provider": "deepseek", "model": "deepseek-v4-flash-vision-exp"}]}})
    judge = build_judge(cfg, build_chat(cfg))
    assert isinstance(judge, EnsembleJudge)
    assert judge.labels == ["dashscope:qwen3-vl-plus", "volcengine:doubao-seed-1-6-vision-250815",
                            "zhipu:glm-4.6v-flash", "deepseek:deepseek-v4-flash-vision-exp"]
    assert judge.members[2].chat.thinking == "disabled" and judge.members[2].chat.supports_json_mode is False
    assert judge.max_vote_rounds == 4
    assert judge.revote_temperature == 0.5
