import os


def _traj(rounds, final_image, accepted=False):
    return {"prompt_id": "x", "method": "agent", "prompt": "p",
            "constraints": [{"id": "c1", "type": "count", "text": "t"},
                            {"id": "c2", "type": "attribute", "text": "t"}],
            "rounds": rounds, "accepted": accepted, "final_image": final_image,
            "ledger": {"exec": 2, "calls": 3, "in_tokens": 10, "out_tokens": 5, "secs": 1.0}}


def _round(no, img, sat):
    state = "satisfied" if sat else "violated"
    return {"round_no": no, "image": img, "action": {},
            "verdicts": [{"constraint_id": "c1", "state": state, "evidence": ""},
                         {"constraint_id": "c2", "state": state, "evidence": ""}]}


def test_final_verdicts_follows_final_image():
    from src.eval.metrics import final_verdicts
    t = _traj([_round(1, "img_good", True), _round(2, "img_bad", False)], final_image="img_good")
    assert final_verdicts(t)[0]["state"] == "satisfied"


def test_final_verdicts_falls_back_to_last_round():
    from src.eval.metrics import final_verdicts
    t = _traj([_round(1, "a", False), _round(2, "b", True)], final_image="unknown")
    assert final_verdicts(t)[0]["state"] == "satisfied"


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

def _traj_with_atom(atom, sat):
    from tests.test_eval import _traj, _round
    t = _traj([_round(1, "i", sat), _round(2, "j", sat)], "i")
    t["atom_count"] = atom
    return t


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
