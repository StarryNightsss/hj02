from src.baselines.baselines import run_bestofn, run_direct
from src.core.ledger import Ledger
from src.data.constraints import Constraint, Type
from tests.fakes import FakeGenerator
from tests.fakes import FakeJudge


def test_run_direct_single_exec():
    led = Ledger()
    img = run_direct(FakeGenerator(), "p", led)
    assert img.startswith("fake://")
    assert led.exec == 1


def test_run_bestofn_budget():
    led = Ledger()
    cons = [Constraint("c1", Type.COUNT, "t")]
    img = run_bestofn(FakeGenerator(), FakeJudge(ok_every=3), "p", cons, 8, led)
    assert led.exec == 8
    assert led.calls == 8
    assert img
