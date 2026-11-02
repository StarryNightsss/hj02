"""Functional regression tests; shared setup lives in tests.support."""

import json
import os
from src.core.rundir import _experiment_of, find_runs, make_run_dir, write_meta


def _fake_run(base, exp):
    run = make_run_dir(base, exp)
    d = os.path.join(run, "trajectories")
    with open(os.path.join(d, "p1.json"), "w", encoding="utf-8") as f:
        json.dump({"prompt_id": "p1", "rounds": []}, f)
    return run


def test_make_run_dir_never_overwrites(tmp_path):
    base = str(tmp_path)
    a = make_run_dir(base, "exp")
    b = make_run_dir(base, "exp")
    assert a != b
    assert os.path.isdir(a) and os.path.isdir(b)


def test_experiment_name_parsing():
    assert _experiment_of("20260115-164512_main_loop") == "main_loop"
    assert _experiment_of("20260115-164512_main_loop_2") == "main_loop"
    assert _experiment_of("20260115-164512_b0_dev") == "b0_dev"
    assert _experiment_of("20260115-164512_b0_dev_3") == "b0_dev"


def test_find_runs_picks_latest(tmp_path):
    base = str(tmp_path)
    _fake_run(base, "exp")
    second = _fake_run(base, "exp")
    resolved = find_runs(base, ["exp"])
    assert resolved["exp"] == second


def test_find_runs_keeps_all_when_no_names(tmp_path):
    base = str(tmp_path)
    _fake_run(base, "a")
    _fake_run(base, "b")
    assert len(find_runs(base)) == 2


def test_find_runs_missing(tmp_path):
    assert find_runs(str(tmp_path), ["nope"]) == {}


def test_write_meta_fields(tmp_path):
    run = make_run_dir(str(tmp_path), "exp")

    class Cfg:
        generator = {"provider": "seedream", "model": "m1"}
        judge = {"model": "j1"}
        agent = {"mode": "loop", "budget": 8, "max_rounds": 8,
                 "rewrites": 4, "max_repair": 2, "ablation": {"no_rewrites": False}}

    meta = write_meta(run, Cfg(), "exp", {"split": "dev"})
    assert meta["generator"] == "seedream"
    assert meta["mode"] == "loop"
    assert meta["split"] == "dev"
    on_disk = json.load(open(os.path.join(run, "meta.json"), encoding="utf-8"))
    assert on_disk["budget"] == 8
