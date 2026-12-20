from pathlib import Path
import pytest

from src.core.config import load
from src.data.taskset import prepare_taskset
from src.eval.comparison import compare_runs
from src.eval.loader import load_trajectories
from src.experiment import run_experiment
from tests.fakes import FakeGenerator, FakeJudge, FakeParser
from tests.support import one_count_constraint_list
from tools.checkrun import check_trajectory


@pytest.mark.parametrize("early_stop", [False, True])
def test_all_four_methods_share_frozen_task_and_valid_artifacts(tmp_path, early_stop):
    taskset = tmp_path / "set"
    prepare_taskset([{"id": "shared", "prompt": "one cat"}], FakeParser(one_count_constraint_list()), taskset)
    cfg = load()
    cfg["baseline"]["stop_on_success"] = early_stop
    cfg["agent"]["budget"] = cfg["baseline"]["n"] = 2
    cfg["runs"]["dir"] = str(tmp_path / "runs")
    class NoParseChat:
        ledger = None
        def complete_json(self, *args):
            raise AssertionError("Accepted initial image must not parse or request decisions")
    runs = {}
    for method in ("b0", "b1", "rule", "loop"):
        directory = run_experiment(cfg, taskset, method, method,
                                   backends=(FakeGenerator(), FakeJudge(ok_every=1), NoParseChat()))
        rows = load_trajectories(directory)
        runs[method] = rows
        assert rows[0]["accepted"] and not check_trajectory(rows[0])
        assert rows[0]["ledger"]["exec"] == (2 if method == "b1" and not early_stop else 1)
        assert rows[0]["parse_trace"]["status"] == "prepared"
        assert (Path(directory) / "meta.json").exists()
    for method in ("b0", "rule", "loop"):
        assert compare_runs(runs["b1"], runs[method])["comparable"]


@pytest.mark.parametrize("method", ["b0", "b1", "rule", "loop"])
def test_parse_failure_does_not_disappear_or_trigger_generation(tmp_path, method):
    class BadParser:
        def parse(self, prompt):
            raise ValueError("bad parse")
    prepare_taskset([{"id": "failed", "prompt": "p"}], BadParser(), tmp_path / "set")
    cfg = load()
    cfg["runs"]["dir"] = str(tmp_path / "runs")
    generator = FakeGenerator()
    directory = run_experiment(cfg, tmp_path / "set", method, method, backends=(generator, FakeJudge(), None))
    row = load_trajectories(directory)[0]
    assert row["stop_reason"] == "parse_failed" and not row["accepted"]
    assert generator.n == row["ledger"]["exec"] == 0
    assert not check_trajectory(row)


def test_reuse_refuses_different_frozen_constraints_before_backend_calls(tmp_path):
    from src.core.rundir import save_trajectory
    from tests.support import single_task
    taskset = tmp_path / "set"
    prepare_taskset([{"id": "a", "prompt": "p"}], FakeParser(one_count_constraint_list()), taskset)
    row = single_task()
    row["prompt"] = "p"
    row["prompt_id"] = "a"
    save_trajectory(tmp_path / "old", row)
    cfg = load()
    cfg["runs"]["dir"] = str(tmp_path / "runs")
    with pytest.raises(ValueError, match="constraints differ"):
        run_experiment(cfg, taskset, "rule", "reuse", initial_trajectory=str(tmp_path / "old/trajectories/a.json"),
                       backends=(FakeGenerator(), FakeJudge(), None))
