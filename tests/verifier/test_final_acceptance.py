"""Functional regression tests; shared setup lives in tests.support."""

import pytest
from src.verifier.acceptance import assess, final_selection
from src.verifier.state import State, Verdict
from tests.support import one_count_constraint_list


@pytest.mark.parametrize("constraints,verdicts,reason", [
    ([], [], "empty_constraints"),
    ([{"id": "c1"}], [], "verdict_id_mismatch"),
    ([{"id": "c1"}], [{"constraint_id": "c2", "state": "satisfied"}], "verdict_id_mismatch"),
    ([{"id": "c1"}, {"id": "c2"}], [{"constraint_id": "c1", "state": "satisfied"}] * 2,
     "duplicate_verdict_id"),
    ([{"id": "c1"}] * 2, [], "duplicate_constraint_id"),
    ([{"id": "c1"}], [{"constraint_id": "c1", "state": "garbage"}], "invalid_state"),
    ([{"id": "c1"}], [{"state": "satisfied"}], "invalid_id"),
])
def test_common_acceptance_rejects_invalid(constraints, verdicts, reason):
    result = assess(constraints, verdicts)
    assert not result.complete and not result.accepted and result.reason == reason


@pytest.mark.parametrize("state,accepted", [(State.SAT, True), (State.UNC, False), (State.VIO, False)])
def test_common_acceptance_objects_and_dicts(state, accepted):
    v = Verdict("c1", state)
    assert assess(one_count_constraint_list(), [v]).accepted is accepted
    assert assess([c.to_dict() for c in one_count_constraint_list()], [v.to_dict()]).accepted is accepted
    assert assess(one_count_constraint_list(), [v]).complete


def test_final_selection_latest_matching_record_and_missing_reference():
    rounds = [{"round_id": "old", "image": "a", "verdicts": [Verdict("c1", State.VIO).to_dict()]},
              {"round_id": "new", "image": "a", "verdicts": [Verdict("c1", State.SAT).to_dict()]},
              {"round_id": "other", "image": "b", "verdicts": [Verdict("c1", State.VIO).to_dict()]}]
    result = final_selection(one_count_constraint_list(), rounds, "a")
    assert result["accepted"] and result["selected_round_id"] == "new"
    missing = final_selection(one_count_constraint_list(), rounds, "missing")
    assert not missing["accepted"] and not missing["final_verdicts"]
    assert missing["final_validation"]["reason"] == "final_image_not_found"
def test_unverified_candidate_cannot_claim_acceptance():
    from src.verifier.acceptance import final_selection
    result = final_selection([{"id": "c1"}], [{"image": "a", "verified": False,
                             "verdicts": [{"constraint_id": "c1", "state": "satisfied"}]}], "a")
    assert not result["accepted"] and result["final_validation"]["reason"] == "candidate_unverified"
