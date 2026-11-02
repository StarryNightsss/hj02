"""Functional regression tests; shared setup lives in tests.support."""

from src.agent.runstate import Round, Workspace


def test_best_round():
    ws = Workspace("p")
    ws.rounds.append(Round(1, "a", [{"constraint_id": "c1", "state": "violated", "evidence": ""}]))
    ws.rounds.append(Round(2, "b", [{"constraint_id": "c1", "state": "satisfied", "evidence": ""}]))
    assert ws.best_round().image == "b"
    assert ws.snapshot()["rounds"][0]["image"] == "a"


def test_ledger_injected():
    from src.core.ledger import Ledger
    led = Ledger()
    ws = Workspace("p", ledger=led)
    ws.ledger.add_exec()
    assert led.exec == 1
