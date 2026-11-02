"""Functional regression tests; shared setup lives in tests.support."""

import pytest
from src.agent.runstate import Round, Workspace
from tests.support import legacy_verdict


def test_transition_matches_source_not_previous_round():
    ws = Workspace("task", rounds=[Round(0, "a", [legacy_verdict()]), Round(1, "b", [legacy_verdict("satisfied")])])
    t = ws.record_transition("a", {"kind": "edit"}, "c", [legacy_verdict()])
    assert t["before"][0]["state"] == "violated"
    assert t["status"] == "verified"
    ws.rounds[0].verdicts[0]["state"] = "uncertain"
    assert t["before"][0]["state"] == "violated"


@pytest.mark.parametrize("output,after,status", [("", None, "failed"), ("b", None, "unverified"),
                                                ("b", [legacy_verdict()], "verified")])
def test_transition_statuses(output, after, status):
    ws = Workspace("task")
    assert ws.record_transition("a", {"kind": "edit"}, output, after)["status"] == status


def test_same_url_transition_keeps_explicit_pre_action_verdicts():
    ws = Workspace("task", rounds=[Round(0, "a", [legacy_verdict("satisfied")])])
    t = ws.record_transition("a", {"kind": "edit"}, "a", [legacy_verdict("satisfied")], before=[legacy_verdict()])
    assert t["before"][0]["state"] == "violated"
