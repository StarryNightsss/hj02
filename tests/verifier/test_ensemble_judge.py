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
                                               "selected": "satisfied"}


def test_tie_between_two_judges_becomes_uncertain():
    judge = EnsembleJudge([
        FakeMember([Verdict("c1", State.SAT)]),
        FakeMember([Verdict("c1", State.VIO)]),
    ])
    out = judge.verify("img", one_count_constraint_list())
    assert out[0].state is State.UNC


def test_three_way_split_becomes_uncertain():
    judge = EnsembleJudge([
        FakeMember([Verdict("c1", State.SAT)]),
        FakeMember([Verdict("c1", State.UNC)]),
        FakeMember([Verdict("c1", State.VIO)]),
    ])
    out = judge.verify("img", one_count_constraint_list())
    assert out[0].state is State.UNC


def test_failed_judge_abstains_and_remaining_majority_decides():
    judge = EnsembleJudge([
        FakeMember([Verdict("c1", State.SAT)]),
        FakeMember([Verdict("c1", State.SAT)]),
        FakeMember([], fail=True),
    ])
    out = judge.verify("img", one_count_constraint_list())
    assert out[0].state is State.SAT
    assert judge.traces[-1]["judges"][2]["status"] == "failed"


def test_lone_surviving_vote_is_uncertain():
    judge = EnsembleJudge([
        FakeMember([Verdict("c1", State.SAT)]),
        FakeMember([], fail=True),
        FakeMember([], fail=True),
    ])
    out = judge.verify("img", one_count_constraint_list())
    assert out[0].state is State.UNC


def test_all_judges_fail_raises():
    judge = EnsembleJudge([FakeMember([], fail=True), FakeMember([], fail=True)])
    with pytest.raises(RuntimeError, match="all judges failed"):
        judge.verify("img", one_count_constraint_list())


def test_build_judge_without_extra_is_single(monkeypatch):
    monkeypatch.setenv("DASHSCOPE_API_KEY", "dash")
    cfg = Cfg({"judge": {"provider": "dashscope", "model": "qwen3-vl-plus", "temperature": 0,
                         "format_repair_retries": 1}})
    assert isinstance(build_judge(cfg, build_chat(cfg)), VLMJudge)


def test_build_judge_with_extra_is_ensemble(monkeypatch):
    monkeypatch.setenv("DASHSCOPE_API_KEY", "dash")
    monkeypatch.setenv("VOLC_ARK_API_KEY", "volc")
    monkeypatch.setenv("ZHIPU_API_KEY", "zhipu")
    cfg = Cfg({"judge": {
        "provider": "dashscope", "model": "qwen3-vl-plus", "temperature": 0,
        "format_repair_retries": 1,
        "extra_judges": [
            {"provider": "volcengine", "model": "doubao-seed-1-6-vision-250815"},
            {"provider": "zhipu", "model": "glm-4.6v"}]}})
    judge = build_judge(cfg, build_chat(cfg))
    assert isinstance(judge, EnsembleJudge)
    assert judge.labels == ["dashscope:qwen3-vl-plus", "volcengine:doubao-seed-1-6-vision-250815",
                            "zhipu:glm-4.6v"]
