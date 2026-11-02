"""清理后的端到端冒烟：确认两种模式都能跑，且预算用满。"""

import json
import os
import re
import shutil
import tempfile
from src.agent.harness import Harness
from src.core.config import Cfg
from src.core.rundir import make_run_dir, write_meta
from src.data.constraints import Constraint, Type
from src.eval.report import build_report, load_trajectories
from src.verifier.state import State, Verdict


EDITS = [
    "Recolor the hat to bright crimson",
    "Add a wooden table beneath the cat",
    "Change the background to deep forest green",
    "Repaint the boots in glossy black leather",
    "Rotate the cat so it faces the viewer",
    "Plant tall sunflowers behind the fence",
    "Widen the doorway behind the subject",
]


class Gen:
    def __init__(self):
        self.n = 0

    def generate(self, prompt):
        self.n += 1
        return "mock://img" + str(self.n)

    def edit(self, image_ref, instruction):
        self.n += 1
        return "mock://img" + str(self.n)


class Judge:
    def verify(self, image_ref, constraints):
        return [Verdict(c.id, State.VIO, "never", 0.0, "") for c in constraints]


class Parser:
    def parse(self, prompt):
        return [Constraint("c" + str(i), Type.ATTRIBUTE, "red", "cat",
                           {"attr": "color", "value": "red"}) for i in (1, 2)]


class Chat:
    def __init__(self):
        self.n = 0

    def complete_json(self, system, user):
        found = re.findall(r"mock://img\d+", user)
        instr = EDITS[self.n % len(EDITS)]
        self.n += 1
        return {"tool_calls": [{"name": "edit", "arguments": {
            "image": found[-1] if found else "", "instruction": instr}}]}

    def vision_json(self, t, u):
        return {}


def cfg_for(mode, budget=8):
    return Cfg({
        "agent": {"mode": mode, "budget": budget, "max_rounds": budget, "rewrites": 0,
                  "max_repair": 2, "llm_diagnose": False, "validate_final": True,
                  "uncertainty_override": False,
                  "ablation": {"no_rewrites": True, "no_diagnose": False,
                               "random_policy": False, "planner": False}},
        "generator": {"provider": "fake", "model": "f"},
        "judge": {"model": "j"},
    })


def main():
    base = os.path.join(tempfile.gettempdir(), "smokeclean")
    shutil.rmtree(base, ignore_errors=True)
    budget = 8

    for mode in ("loop", "rule"):
        cfg = cfg_for(mode, budget)
        run = make_run_dir(base, mode + "_dev")
        write_meta(run, cfg, mode + "_dev", {"split": "dev"})
        chat = Chat() if mode == "loop" else None
        h = Harness(Gen(), Judge(), Parser(), chat, cfg, run)
        ws = h.run("a red cat", "p1", atom_count=2)

        traj = json.load(open(os.path.join(run, "trajectories", "p1.json"),
                              encoding="utf-8"))
        kinds = {}
        for r in traj["rounds"]:
            k = r["action"].get("kind")
            kinds[k] = kinds.get(k, 0) + 1
        print(f"{mode}: exec={ws.ledger.exec}/{budget} stop={ws.stop_reason} kinds={kinds}")
        print(f"      用满预算={ws.ledger.exec == budget} "
              f"有prompt={'prompt' in traj} 有图={bool(traj.get('final_local'))}")

    runs = {}
    for d in sorted(os.listdir(base)):
        full = os.path.join(base, d)
        if os.path.isdir(os.path.join(full, "trajectories")):
            runs[d.rsplit("_", 1)[0]] = load_trajectories(full)
    rows = build_report(runs, out_dir=os.path.join(base, "tables"))
    print("汇总表:", [r["run"] for r in rows])
    print("SMOKE OK")


if __name__ == "__main__":
    main()
