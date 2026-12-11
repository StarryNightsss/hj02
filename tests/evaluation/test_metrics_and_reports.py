"""Functional regression tests; shared setup lives in tests.support."""

import os
import pytest
from src.eval.cost import aggregate_cost
from src.eval.metrics import aggregate, atomicity_buckets, resolve_final
from src.eval.report import build_report, efficiency
from tests.support import _round, _traj, _traj_with_atom, single_task


def test_final_verdicts_follows_final_image():
    from src.eval.metrics import final_verdicts
    t = _traj([_round(1, "img_good", True), _round(2, "img_bad", False)], final_image="img_good")
    assert final_verdicts(t)[0]["state"] == "satisfied"


def test_final_verdicts_missing_image_does_not_borrow_last_round():
    from src.eval.metrics import final_verdicts
    t = _traj([_round(1, "a", False), _round(2, "b", True)], final_image="unknown")
    assert final_verdicts(t) == []


def test_aggregate_uses_delivered_image():
    from src.eval.metrics import aggregate
    t = _traj([_round(1, "img_good", True), _round(2, "img_bad", False)], final_image="img_good")
    m = aggregate([t])
    assert m["prompt_rate"] == 1.0
    assert m["types"]["count"] == 1.0


def test_aggregate_empty_and_broken():
    from src.eval.metrics import aggregate
    assert aggregate([])["prompt_rate"] == 0.0
    assert aggregate([_traj([], "x")])["prompt_rate"] == 0.0


def test_build_report_no_crash(tmp_path):
    from src.eval.report import build_report
    rows = build_report({"empty": []}, out_dir=str(tmp_path))
    assert rows == []
    assert os.path.exists(os.path.join(str(tmp_path), "summary.csv"))


def test_build_report_union_columns(tmp_path):
    from src.eval.report import build_report
    a = _traj([_round(1, "i", True)], "i")
    b = _traj([_round(1, "i", True)], "i")
    b["constraints"] = [{"id": "c1", "type": "spatial", "text": "t"},
                        {"id": "c2", "type": "spatial", "text": "t"}]
    rows = build_report({"a": [a], "b": [b]}, out_dir=str(tmp_path))
    assert len(rows) == 2
    with open(os.path.join(str(tmp_path), "summary.csv"), encoding="utf-8-sig") as f:
        header = f.readline()
    assert "type_count" in header and "type_spatial" in header


def test_atomicity_buckets():
    from src.eval.metrics import atomicity_buckets
    trajs = [_traj_with_atom(3, True), _traj_with_atom(3, False),
             _traj_with_atom(9, True)]
    b = atomicity_buckets(trajs)
    assert b[3] == 0.5
    assert b[9] == 1.0


def test_atomicity_falls_back_to_constraint_count():
    from src.eval.metrics import atomicity_of
    t = {"atom_count": None, "constraints": [{"id": "c1"}, {"id": "c2"}]}
    assert atomicity_of(t) == 2


def test_efficiency_relative_to_baseline():
    from src.eval.report import efficiency
    base = 0.30
    row = {"prompt_rate": 0.70, "exec": 8, "calls": 20, "in_tokens": 10000, "out_tokens": 2000}
    e = efficiency(base, row)
    assert abs(e["dP"] - 0.40) < 1e-9
    assert abs(e["dP_per_exec"] - 0.05) < 1e-9
    assert abs(e["dP_per_call"] - 0.02) < 1e-9
    assert abs(e["dP_per_kTok"] - 0.40 / 12) < 1e-3


def test_report_adds_efficiency_columns(tmp_path):
    import os
    from src.eval.report import build_report
    a = _traj_with_atom(3, False)
    b = _traj_with_atom(3, True)
    from src.core.provenance import digest_json
    common = {"version": 1, "taskset_sha256": "same"}
    for row in (a, b):
        row["provenance"] = {"experiment_protocol": {"common": common, "common_sha256": digest_json(common),
                                                    "method": "loop", "image_budget": 8}}
    rows = build_report({"b0": [a], "agent": [b]}, out_dir=str(tmp_path), baseline="b0")
    agent = next(r for r in rows if r["run"] == "agent")
    assert "dP_per_exec" in agent and agent["dP"] > 0
    with open(os.path.join(str(tmp_path), "summary.csv"), encoding="utf-8-sig") as f:
        header = f.readline()
    assert "atom3" in header and "dP_per_call" in header


def test_load_trajectories_reads_json(tmp_path):
    import json
    import os
    from src.eval.report import load_trajectories
    d = tmp_path / "trajectories"
    d.mkdir()
    (d / "a.json").write_text(json.dumps({"prompt_id": "a", "rounds": []}), encoding="utf-8")
    (d / "b.json").write_text(json.dumps({"prompt_id": "b", "rounds": []}), encoding="utf-8")
    (d / "ignore.txt").write_text("x", encoding="utf-8")
    trajs = load_trajectories(str(tmp_path))
    assert [t["prompt_id"] for t in trajs] == ["a", "b"]
    assert isinstance(trajs[0], dict)
    assert os.path.isdir(str(d))


def test_load_trajectories_missing_dir(tmp_path):
    from src.eval.report import load_trajectories
    assert load_trajectories(str(tmp_path)) == []


def test_all_task_denominator_and_valid_task_rate():
    good, failed = single_task(), single_task()
    failed.update(rounds=[], stop_reason="generate_failed")
    failed["atom_count"] = good["atom_count"] = 3
    result = aggregate([good, failed])
    assert result["n"] == 2 and result["valid_n"] == 1 and result["invalid_n"] == 1
    assert result["prompt_rate"] == .5 and result["valid_prompt_rate"] == 1
    assert result["failure_rate"] == .5 and result["execution_failure_n"] == 1
    assert atomicity_buckets([good, failed])[3] == .5


def test_duplicate_url_requires_explicit_round_reference():
    t = _traj([_round(0, "a", False), _round(1, "a", True)], "a")
    assert resolve_final(t)[1] == "legacy_final_image_missing_or_ambiguous"
    t["selected_round_id"] = "round_1"
    t["final_verdicts"] = t["rounds"][1]["verdicts"]
    assert resolve_final(t)[1] == "ok"
    assert aggregate([t])["prompt_rate"] == 1


@pytest.mark.parametrize("change,reason", [
    ({"selected_round_id": "round_99"}, "selected_round_missing_or_duplicate"),
    ({"selected_round_id": "round_0", "final_image": "other"}, "selected_image_mismatch_or_unverified"),
    ({"selected_round_id": "round_0", "final_verdicts": []}, "final_verdicts_mismatch"),
])
def test_reference_errors_are_reported(change, reason):
    t = single_task()
    t.update(change)
    assert resolve_final(t)[1] == reason
    assert aggregate([t])["reference_errors"][0]["reason"] == reason
    assert aggregate([t])["prompt_rate"] == 0


def test_explicit_duplicate_round_id_is_invalid():
    t = single_task()
    t["rounds"] *= 2
    for r in t["rounds"]:
        r["round_id"] = "duplicate"
    t["selected_round_id"] = "duplicate"
    assert resolve_final(t)[1] == "selected_round_missing_or_duplicate"


def test_incomplete_verdict_set_cannot_make_full_task_success():
    t = single_task()
    t["rounds"][0]["verdicts"].pop()
    assert aggregate([t])["prompt_rate"] == 0


def test_efficiency_invariant_to_dataset_replication():
    a, b = single_task(), single_task(False)
    for t in (a, b):
        t["ledger"]["token_usage_complete"] = True
    def row(items):
        return {**aggregate(items), **aggregate_cost(items)}
    assert efficiency(.2, row([a, b])) == efficiency(.2, row([a, b] * 3))


def test_missing_or_unknown_cost_never_becomes_precise_zero():
    t = single_task()
    t["ledger"].pop("calls")
    cost = aggregate_cost([t])
    assert cost["calls_avg"] is None and cost["calls_known_n"] == 0
    assert not cost["token_usage_complete"] and cost["in_tokens_avg"] is None
    assert efficiency(.1, {"prompt_rate": .5, **cost})["dP_per_kTok"] is None


def test_report_does_not_compare_unmatched_task_sets(tmp_path):
    a, b = single_task(), single_task()
    b["prompt_id"] = "other"
    rows = build_report({"a": [a], "b": [b]}, str(tmp_path))
    assert rows[1]["comparison_status"] == "unmatched_or_duplicate_tasks"
    assert "dP" not in rows[1]


def test_explicit_validation_mismatch_not_silently_accepted():
    t = single_task()
    t["final_validation"] = {"complete": True, "accepted": False, "reason": "not_satisfied"}
    assert resolve_final(t)[1] == "final_validation_mismatch"


def test_empty_named_baseline_uses_available_reference(tmp_path):
    assert build_report({"empty": [], "actual": [single_task()]}, str(tmp_path), baseline="empty")[0]["run"] == "actual"
