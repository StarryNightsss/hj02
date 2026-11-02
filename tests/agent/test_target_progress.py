"""Functional regression tests; shared setup lives in tests.support."""

from copy import deepcopy
import copy
import pytest
from src.agent.loop_policy import LoopPolicy
from src.core.errors import HarnessError
from src.data.constraints import Constraint, Type
from src.verifier.observation import target_change
from tests.support import action_constraint, action_fact, check_observation, count_constraint, count_observation, existence_constraint, no_gain_feedback, parsed_verdict, record_route, witness_observation
from tests.support import grounded_count_observation


def test_progress_uses_comparable_checks_not_text_or_score():
    a = parsed_verdict(action_constraint(), check_observation(("supported", "unclear", "contradicted")), "violated").to_dict()
    same = copy.deepcopy(a)
    same.update(score=0.99, evidence="background much sharper")
    assert not target_change(a, same)["improved"]
    b = parsed_verdict(action_constraint(), check_observation(("supported", "supported", "contradicted")), "violated").to_dict()
    assert target_change(a, b)["improved"]
    reversed_roles = parsed_verdict(action_constraint(), check_observation(("contradicted", "supported", "supported")), "violated").to_dict()
    assert not target_change(a, reversed_roles)["improved"]


def test_clear_count_distance_is_observed_progress():
    a = parsed_verdict(count_constraint(n=2), count_observation(5), "violated").to_dict()
    b = parsed_verdict(count_constraint(n=2), count_observation(3), "violated").to_dict()
    assert target_change(a, b)["improved"]


def test_new_urls_do_not_reset_target_stall_and_other_strategy_is_available():
    p = LoopPolicy()
    for parent, output in (("a", "b"), ("b", "c")):
        p.record_target({"image": parent, "constraint_id": "c1", "strategy": "pose"}, no_gain_feedback(parent, output))
    with pytest.raises(HarnessError) as err:
        p.before_tool("edit", {"image": "c", "constraint_id": "c1", "strategy": "pose"})
    assert err.value.code == "target_stalled"
    assert p.before_tool("edit", {"image": "c", "constraint_id": "c1", "strategy": "layout"})
    assert "pose" not in p.route_options()["c1"]["available_strategies"]


def test_branch_roots_are_bounded_but_serial_steps_are_not_new_branches():
    p = LoopPolicy(max_branch_roots=2, max_target_strategy_failures=99)
    for parent, output in (("a", "b"), ("b", "c"), ("x", "y")):
        p.record_target({"image": parent, "constraint_id": "c1", "strategy": "pose"}, no_gain_feedback(parent, output))
    assert p.target_routes["c1"]["branch_roots"] == ["a", "x"]
    with pytest.raises(HarnessError) as err:
        p.before_tool("edit", {"image": "z", "constraint_id": "c1", "strategy": "layout"})
    assert err.value.code == "branch_limit"
    assert p.before_tool("edit", {"image": "a", "constraint_id": "c1", "strategy": "layout"})


def test_format_recovery_not_target_progress():
    c = existence_constraint()
    bad = parsed_verdict(c, {**count_observation(1), "observed_count": 4}).to_dict()
    good = parsed_verdict(c, witness_observation()).to_dict()
    assert not target_change(bad, good)["improved"]
    assert target_change(bad, good)["reason"] == "uncomparable_observation_or_format_recovery"


def test_a_b_a_b_is_recovery_not_new_breakthrough():
    p, a, b = LoopPolicy(), action_fact("unclear"), action_fact("supported")
    assert record_route(p, a, b)["outcome"] == "historical_breakthrough"
    assert record_route(p, b, a, parent="b", image="c")["outcome"] == "regression"
    again = record_route(p, a, b, parent="c", image="d")
    assert again["parent_gain"] and not again["observed_gain"] and again["outcome"] == "historical_recovery"
    assert p.target_routes["c1"]["failures"]["pose"] == 2
    with pytest.raises(HarnessError) as error:
        p.before_tool("edit", {"constraint_id": "c1", "strategy": "pose", "image": "d"})
    assert error.value.code == "target_stalled"


def test_breakthrough_does_not_clear_other_strategy_or_cumulative_failures():
    p, a, b = LoopPolicy(), action_fact("unclear"), action_fact("supported")
    record_route(p, a, a, strategy="layout")
    record_route(p, a, a, strategy="pose", parent="b", image="c")
    record_route(p, a, b, strategy="pose", parent="c", image="d")
    route = p.target_routes["c1"]
    assert route["failures"] == {"layout": 1, "pose": 0}
    assert route["cumulative_failures"] == {"layout": 1, "pose": 1}


def test_gain_flag_without_actual_observations_cannot_reset_stall():
    p = LoopPolicy()
    for i in range(2):
        p.record_target({"constraint_id": "c1", "strategy": "pose", "image": str(i)},
                        {"verified": True, "image": str(i + 1), "target_progress": {"improved": True}})
    assert p.target_routes["c1"]["failures"]["pose"] == 2


@pytest.mark.parametrize("case", ["background", "score", "unverified", "other_regression"])
def test_no_safe_new_target_evidence_no_reset(case):
    p, a = LoopPolicy(), action_fact("unclear")
    b = action_fact("supported") if case in ("unverified", "other_regression") else deepcopy(a)
    if case == "background":
        b["evidence"] = "background much sharper and saturated"
    elif case == "score":
        b["score"] = .99
    result = record_route(p, a, b, verified=case != "unverified", regressed=["c2"] if case == "other_regression" else [])
    assert not result["observed_gain"] and p.target_routes["c1"]["failures"]["pose"] == 1


def test_different_parent_does_not_erase_historical_frontier():
    p, a, b = LoopPolicy(), action_fact("unclear"), action_fact("supported")
    record_route(p, a, b)
    result = record_route(p, a, b, parent="old_parent", image="new_url", strategy="layout")
    assert result["outcome"] == "historical_recovery" and not result["observed_gain"]


def test_count_distance_restoration_not_new_best():
    c, p = count_constraint(n=2), LoopPolicy()
    a = parsed_verdict(c, count_observation(5), "violated").to_dict()
    b = parsed_verdict(c, count_observation(3), "violated").to_dict()
    assert record_route(p, a, b)["observed_gain"]
    record_route(p, b, a, parent="b", image="c")
    assert not record_route(p, a, b, parent="c", image="d")["observed_gain"]


def test_first_target_attempt_also_knows_historical_candidates():
    p, a, b = LoopPolicy(), action_fact("unclear"), action_fact("supported")
    args = {"constraint_id": "c1", "strategy": "pose", "image": "old_parent"}
    p.record_target(args, {"verified": True, "image": "new", "before_target": a, "target_verdict": b,
                           "historical_targets": [a, b], "target_progress": target_change(a, b)})
    assert p.target_routes["c1"]["attempts"][-1]["outcome"] == "historical_recovery"


def test_exact_distance_regression_is_explicit():
    c = count_constraint(n=2)
    a = parsed_verdict(c, count_observation(3), "violated").to_dict()
    b = parsed_verdict(c, count_observation(5), "violated").to_dict()
    delta = target_change(a, b)
    assert delta["regressed"] and delta["distance_delta"] == -2


def test_at_least_count_uses_shortfall_not_absolute_distance():
    c = Constraint("c1", Type.COUNT, "at least", "object", {"mode": "at_least", "n": 3})
    a = parsed_verdict(c, count_observation(1), "violated").to_dict()
    b = parsed_verdict(c, count_observation(2), "violated").to_dict()
    assert target_change(a, b)["improved"]


def test_coverage_format_recovery_updates_score_but_does_not_reset_global_stall():
    p = LoopPolicy()
    p.observe(.7)
    p.observe(.7)
    previous = p.stall
    p.observe(.9, allow_stall_reset=False)
    assert p.best_coverage == .9 and p.stall == previous + 1


def test_trusted_new_coverage_can_reset_global_stall():
    p = LoopPolicy()
    p.observe(.7)
    p.observe(.7)
    p.observe(.9, allow_stall_reset=True)
    assert p.stall == 0


def test_region_or_background_change_alone_is_not_count_progress():
    c = count_constraint(n=3)
    obs = grounded_count_observation(c, 2)
    before = parsed_verdict(c, obs, "violated").to_dict()
    obs["instances"][0]["bbox"] = [.7, .1, .9, .3]
    after = parsed_verdict(c, obs, "violated").to_dict()
    after.update(score=.99, evidence="background color and sharpness improved")
    assert not target_change(before, after)["improved"]
