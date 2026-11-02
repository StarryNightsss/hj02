"""Functional regression tests; shared setup lives in tests.support."""

from copy import deepcopy
from src.agent.runstate import Round, Workspace
from src.data.constraints import Constraint, Type
from src.verifier.ranking import choose_candidate
from src.verifier.state import State, Verdict
from tests.support import action_constraint, action_fact, candidate_round, check_observation, count_constraint, count_observation, parsed_verdict


def test_ranking_prefers_observed_progress_without_relaxing_acceptance():
    c = action_constraint()
    a = parsed_verdict(c, check_observation(("supported", "unclear", "contradicted")), "violated").to_dict()
    b = parsed_verdict(c, check_observation(("supported", "supported", "contradicted")), "violated").to_dict()
    ws = Workspace("p", constraints=[c], rounds=[candidate_round(0, [a]), candidate_round(1, [b])])
    assert ws.best_round().round_no == 1
    assert not ws.selection_notes["accepted"] and ws.selection_notes["comparable_check_count"] == 3
    assert ws.selection_notes["quality"] == "not_evaluated"


def test_ranking_excludes_unverified_or_incomplete_candidates():
    good = Verdict("c1", State.VIO, score=0.5).to_dict()
    full = Verdict("c1", State.SAT).to_dict()
    ws = Workspace("p", constraints=[count_constraint()], rounds=[candidate_round(0, [good]),
                   candidate_round(1, [full], verified=False), candidate_round(2, [])])
    assert ws.best_round().round_no == 0


def test_old_missing_progress_and_quality_are_not_penalized():
    legacy = Verdict("c1", State.VIO, score=0.5).to_dict()
    new = parsed_verdict(action_constraint(), check_observation(("supported", "supported", "contradicted")), "violated").to_dict()
    ws = Workspace("p", constraints=[action_constraint()], rounds=[candidate_round(0, [legacy]), candidate_round(1, [new])])
    ws.rounds[1].quality = {"sharpness": 100, "saturation": 100}
    assert ws.best_round().round_no == 0
    assert ws.selection_notes["comparable_check_count"] == 0


def test_ranking_clear_count_distance_and_full_acceptance():
    c = count_constraint(n=2)
    a = parsed_verdict(c, count_observation(5), "violated").to_dict()
    b = parsed_verdict(c, count_observation(3), "violated").to_dict()
    ws = Workspace("p", constraints=[c], rounds=[candidate_round(0, [a]), candidate_round(1, [b])])
    assert ws.best_round().round_no == 1
    ws.rounds.append(candidate_round(2, [parsed_verdict(c, count_observation(2)).to_dict()]))
    assert ws.best_round().round_no == 2 and ws.selection_notes["accepted"]


def test_same_coverage_regression_is_not_hidden_by_progress():
    constraints = [count_constraint(), Constraint("c2", Type.ATTRIBUTE, "red", "object")]
    a = [Verdict("c1", State.SAT).to_dict(), Verdict("c2", State.VIO).to_dict()]
    b = [Verdict("c1", State.VIO).to_dict(), Verdict("c2", State.SAT).to_dict()]
    ws = Workspace("p", constraints=constraints,
                   rounds=[candidate_round(0, a), candidate_round(1, b, regressed=["c1"])])
    assert ws.best_round().round_no == 0


def test_score_background_only_does_not_promote_evidence_candidate():
    a = action_fact("unclear")
    b = deepcopy(a)
    b.update(score=.99, evidence="sharp grass and vivid sky")
    first, second = Round(0, "a", [a]), Round(1, "b", [b])
    best, notes = choose_candidate([first, second], [action_constraint()])
    assert best is first and not notes["score_used_as_tiebreaker"]
