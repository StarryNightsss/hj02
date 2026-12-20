from copy import deepcopy
import pytest

from src.core.provenance import digest_json
from src.eval.comparison import compare_runs
from src.eval.report import build_report
from tests.support import single_task


def comparable_task(method="b1", budget=8):
    row = single_task()
    common = {"version": 1, "taskset_sha256": "test-set", "generator": "same", "judge": "same"}
    row["provenance"] = {"experiment_protocol": {"common": common, "common_sha256": digest_json(common),
                                                "method": method, "image_budget": budget}}
    return row


def test_different_constraints_never_get_gain_columns(tmp_path):
    left = comparable_task()
    right = deepcopy(left)
    right["constraints"][1].update(params={"attr": "color", "value": "blue"})
    rows = build_report({"b1": [left], "loop": [right]}, str(tmp_path), "b1")
    assert rows[1]["comparison_status"] == "constraint_mismatch" and "dP" not in rows[1]


def test_legacy_results_are_readable_but_not_controlled_comparisons():
    assert compare_runs([single_task()], [single_task()])["status"] == "legacy_unverified_protocol"


def test_equal_budget_and_common_conditions_required():
    left, right = comparable_task(), comparable_task("loop", 4)
    assert compare_runs([left], [right])["status"] == "budget_protocol_mismatch"
    right["provenance"]["experiment_protocol"]["image_budget"] = 8
    assert compare_runs([left], [right])["comparable"]
    right["provenance"]["experiment_protocol"]["common"]["judge"] = "other"
    assert not compare_runs([left], [right])["comparable"]


def test_b0_exception_is_explicit_one_request():
    left, right = comparable_task("b0", 1), comparable_task("loop", 8)
    left["ledger"]["exec"] = 1
    assert compare_runs([left], [right])["comparable"]
    left["provenance"]["experiment_protocol"]["image_budget"] = 2
    assert not compare_runs([left], [right])["comparable"]


def local_task(mode):
    from src.editing.local_editor import settings
    task = comparable_task("loop")
    protocol = task["provenance"]["experiment_protocol"]
    protocol["common"]["local_edit_execution_version"] = 1
    protocol["common_sha256"] = digest_json(protocol["common"])
    protocol["editing_policy"] = settings({"mode": mode})
    return task


def test_local_edit_ablation_is_explicit_in_report(tmp_path):
    left, right = local_task("off"), local_task("auto")
    result = compare_runs([left], [right])
    assert result["comparable"] and result["editing_policy_interventions"][0]["reference"]["mode"] == "off"
    rows = build_report({"off": [left], "auto": [right]}, str(tmp_path), "off")
    assert "editing_policy_interventions" in rows[1]


@pytest.mark.parametrize("bad", [None, {"mode": "invalid"}])
def test_missing_or_invalid_local_policy_is_never_inferred(bad):
    left, right = local_task("off"), local_task("auto")
    for row in (left, right):
        row["provenance"]["experiment_protocol"]["editing_policy"] = bad
    assert not compare_runs([left], [right])["comparable"]


@pytest.mark.parametrize("reverse", [False, True])
def test_mixed_editing_policies_within_run_are_rejected(reverse):
    left = [local_task("off"), local_task("off")]
    right = [local_task("auto"), local_task("required")]
    left[1]["prompt_id"] = right[1]["prompt_id"] = "other"
    if reverse:
        left.reverse()
        right.reverse()
    assert compare_runs(left, right)["status"] == "mixed_editing_policies"
