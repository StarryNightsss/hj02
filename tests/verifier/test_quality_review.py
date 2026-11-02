"""Functional regression tests; shared setup lives in tests.support."""

import pytest
from src.agent.harness import Harness
from src.agent.runstate import Round
from src.core.ledger import Ledger
from src.verifier.quality import DIMENSIONS, QualityReviewer, parse_quality
from src.verifier.ranking import choose_candidate
from tests.fakes import FakeGenerator, FakeJudge, FakeParser
from tests.support import QualityChat, carrying_constraint, legacy_verdict, make_cfg, quality_response


def test_quality_disabled_and_budget_caching():
    chat, ledger = QualityChat(), Ledger()
    assert QualityReviewer(chat, ledger).review("a")["status"] == "not_evaluated"
    assert chat.calls == 0
    q = QualityReviewer(chat, ledger, True, 1)
    first = q.review("a")
    first["checks"].clear()
    assert q.review("a")["checks"]
    assert q.review("b")["status"] == "not_evaluated"
    assert chat.calls == 1 and ledger.calls == 1


def test_quality_failure_consumes_budget_without_retry():
    chat, ledger = QualityChat(error=True), Ledger()
    q = QualityReviewer(chat, ledger, True, 1)
    assert q.review("a")["status"] == "error"
    assert q.review("a")["status"] == "error"
    assert q.review("b")["status"] == "not_evaluated"
    assert chat.calls == 1


@pytest.mark.parametrize("value", [{}, {"checks": {}}, {"checks": {k: {} for k in DIMENSIONS}}])
def test_missing_quality_is_unknown(value):
    assert parse_quality(value)["status"] == "uncertain"


def test_quality_tie_break_never_overrides_task_coverage():
    c = carrying_constraint()
    a = Round(0, "a", [legacy_verdict()], quality=parse_quality(quality_response("fail")))
    b = Round(1, "b", [legacy_verdict()], quality=parse_quality(quality_response()))
    best, notes = choose_candidate([a, b], [c])
    assert best is b and notes["quality_comparable"]
    a.verdicts = [legacy_verdict("satisfied")]
    assert choose_candidate([a, b], [c])[0] is a


def test_unknown_quality_not_perfect_or_penalized():
    a = Round(0, "a", [legacy_verdict()])
    b = Round(1, "b", [legacy_verdict()], quality=parse_quality(quality_response()))
    best, notes = choose_candidate([a, b], [carrying_constraint()])
    assert best is a and not notes["quality_comparable"]


def test_quality_budget_is_separate_from_image_budget_and_acceptance(tmp_path):
    cfg = make_cfg(budget=1, max_rounds=1)
    cfg["agent"]["quality"] = {"enabled": True, "max_calls": 1}
    cfg["agent"]["ablation"]["no_rewrites"] = True
    chat = QualityChat(quality_response("fail"))
    ws = Harness(FakeGenerator(), FakeJudge(ok_every=1), FakeParser(), chat, cfg, str(tmp_path)).run("task", "quality")
    assert ws.accepted and ws.ledger.exec == 1
    assert ws.final_quality["checks"]["structural_coherence"]["state"] == "fail"
    assert chat.calls == 1


def test_baseline_quality_uses_same_budget_and_selected_image():
    from src.baselines.baselines import run_bestofn
    class Alternating(QualityChat):
        def vision_json(self, prompt, image):
            self.calls += 1
            return quality_response("fail" if self.calls == 1 else "pass")
    ledger, chat = Ledger(), Alternating()
    reviewer = QualityReviewer(chat, ledger, True, 2)
    image, cands = run_bestofn(FakeGenerator(), FakeJudge(ok_every=999), "task", [carrying_constraint()], 2,
                             ledger, reviewer)
    assert image == "fake://img_2" and len(cands) == 2
    assert ledger.exec == 2 and chat.calls == 2


def test_baseline_rows_preserve_quality_selected_candidate(monkeypatch):
    from scripts import runbaseline
    from src.verifier.state import Verdict, State
    monkeypatch.setattr(runbaseline, "mirror", lambda image, *args: image)
    candidates = [{"index": i, "image": str(i), "verdicts": [Verdict("c1", State.VIO)],
                   "satisfied": 0, "quality": parse_quality(quality_response())} for i in (1, 2)]
    rows, local, index = runbaseline.candidate_rows(candidates, "unused", "unused", "2")
    assert local == "2" and index == 2 and rows[1]["selected"] and not rows[0]["selected"]


@pytest.mark.parametrize("cap", [-1, True, 1.5])
def test_invalid_quality_budget_rejected(cap):
    with pytest.raises(ValueError):
        QualityReviewer(QualityChat(), Ledger(), True, cap)
