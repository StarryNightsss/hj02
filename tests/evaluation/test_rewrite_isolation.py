"""Functional regression tests; shared setup lives in tests.support."""

from src.agent.harness import Harness
from src.agent.rewrite import validate_rewrites
from tests.fakes import FakeGenerator, FakeJudge, FakeParser
from tests.support import make_cfg


def test_rewrite_guard_falls_back_without_new_model_call():
    accepted, records = validate_rewrites("two red boxes", ["three red boxes", "two blue boxes", "TWO RED BOXES"])
    assert accepted == ["TWO RED BOXES"]
    assert [r["accepted"] for r in records] == [False, False, True]
    assert validate_rewrites("cat chases dog", ["dog chases cat"])[0] == ["cat chases dog"]


def test_original_rewrite_policy_skips_unused_model_call(tmp_path):
    class NoChatCalls:
        def complete_json(self, *args):
            raise AssertionError("rewrite call should be skipped")
    ws = Harness(FakeGenerator(), FakeJudge(ok_every=1), FakeParser(), NoChatCalls(),
                 make_cfg(budget=1, rewrite_policy="original"), str(tmp_path)).run("p", "original")
    assert ws.accepted and ws.provenance["rewrites"] == [] and ws.rewrites == []
    assert ws.provenance["initial_executed_prompt"] == "p"
