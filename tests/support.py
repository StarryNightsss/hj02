"""Shared test factories and scripted backends; no imports from test modules."""

from copy import deepcopy
from src.agent.runstate import Round
from src.core.config import Cfg
from src.data.constraints import Constraint, Type
from src.data.entities import EntityTable
from src.verifier.judge import parse_output
from src.verifier.observation import target_change
from src.verifier.grounding import PROTOCOL
from src.verifier.quality import DIMENSIONS
from tests.fakes import FakeGenerator, FakeJudge, FakeParser


def grounded_anchor(entity, box):
    return {"entity": entity, "bbox": box, "visual_evidence": "a distinct visible subject",
            "integrity": "distinct"}


def grounded_count_observation(c, n):
    obs = count_observation(n)
    obs.update(protocol=PROTOCOL, entity=c.subject_id or c.subject, scope="complete")
    obs["structure"] = {"state": "coherent", "evidence": "distinct subjects; no unresolved part correspondence"}
    for i, row in enumerate(obs["instances"]):
        row.update(grounded_anchor(c.subject_id or c.subject,
                                  [(i + .1) / (n + 1), .2, (i + .7) / (n + 1), .7]))
    if not n:
        obs["scene_evidence"] = "whole image inspected; no identifiable instance"
    return obs


def grounded_pursuit_observation(c, direction="left"):
    boxes = {"left": ([.6, .2, .8, .6], [.1, .2, .3, .6]),
             "right": ([.1, .2, .3, .6], [.6, .2, .8, .6]),
             "up": ([.2, .6, .4, .8], [.2, .1, .4, .3]),
             "down": ([.2, .1, .4, .3], [.2, .6, .4, .8])}
    a, b = boxes[direction]
    obs = check_observation(("supported",) * 3)
    obs.update(protocol=PROTOCOL,
               participants={"subject": grounded_anchor(c.subject_id or c.subject, a),
                             "object": grounded_anchor(c.object_id or c.action_object, b)},
               facts={"subject_direction": direction, "object_direction": direction,
                      "subject_relative_position": "behind", "subject_pose": "active"})
    for row in obs["checks"]:
        row["basis"] = [{"roles": "identity", "pose": "visible_pose", "relation": "relative_layout"}[row["key"]]]
        row["anchors"] = ["subject"] if row["key"] == "pose" else ["subject", "object"]
    obs["participants"]["subject"]["members"] = [{"instance_id": "instance_0", "direction": direction,
        "pose": "active", "relative_position": "behind", "evidence": "visible participant pose and direction"}]
    obs["participants"]["object"]["members"] = [{"instance_id": "instance_0", "direction": direction,
                                                "evidence": "visible target direction"}]
    return obs


def make_cfg(**agent):
    ablation = {"no_rewrites": False, "no_diagnose": False,
                "random_policy": False, "planner": False}
    ablation.update(agent.pop("ablation", {}))
    return Cfg({
        "agent": {
            "budget": 8, "max_rounds": 8, "rewrites": 4, "max_repair": 2,
            "llm_diagnose": False, "validate_final": True,
            "ablation": ablation, **agent,
        },
        "runs": {"dir": "outputs/runs"},
    })


def make_backends():
    return FakeGenerator(), FakeJudge(ok_every=3), FakeParser()


def make_verdict(cid, state, score, evidence=""):
    return {"constraint_id": cid, "state": state, "evidence": evidence,
            "score": score, "region": ""}


def count_constraint(label="object", n=2):
    return Constraint("c1", Type.COUNT, "count", label, {"mode": "exact", "n": n})


def action_constraint(label="subject"):
    return Constraint("c1", Type.ACTION, "visible action", label,
                      {"action": "follow", "object": "target"})


def count_observation(n, ambiguous=False):
    return {"observed_count": n, "instances": [
        {"id": f"instance_{i}", "location": f"position_{i}", "identifiable": True}
        for i in range(n)], "ambiguous": ambiguous}


def check_observation(states=("supported", "unclear", "unclear")):
    return {"checks": [{"key": key, "state": state, "evidence": f"visible {key} evidence"}
                       for key, state in zip(("roles", "pose", "relation"), states)]}


def parsed_verdict(c, obs, state="satisfied", score=0.5):
    return parse_output({"verdicts": [{"constraint_id": c.id, "state": state,
                                      "score": score, "observation": obs}]}, [c])[0]


def no_gain_feedback(parent, image):
    return {"verified": True, "image": image, "parent_image": parent,
            "target_progress": {"improved": False, "reason": "no_observed_gain"}, "regressed": []}


def candidate_round(no, states, image=None, **kwargs):
    return Round(no, image or f"image_{no}", states, **kwargs)


def legacy_verdict(state="violated"):
    return {"constraint_id": "c1", "state": state, "score": 1.0 if state == "satisfied" else 0.0,
            "evidence": "visible relation"}


def carrying_constraint(subject="person"):
    return Constraint("c1", Type.ACTION, "carrying a box", subject,
                      {"action": "carrying", "object": "box"})


def quality_response(state="pass"):
    return {"checks": {k: {"state": state, "evidence": "visible evidence"} for k in DIMENSIONS}}


class QualityChat:
    def __init__(self, result=None, error=False):
        self.calls = 0
        self.result = result or quality_response()
        self.error = error

    def vision_json(self, prompt, image):
        self.calls += 1
        if self.error:
            raise RuntimeError("synthetic failure")
        return deepcopy(self.result)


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


def _traj_with_atom(atom, sat):
    t = _traj([_round(1, "i", sat), _round(2, "j", sat)], "i")
    t["atom_count"] = atom
    return t


class ScriptedChat:
    """按预设脚本返回决策，模拟模型。"""

    def __init__(self, script):
        self.script = list(script)
        self.calls = 0
        self.seen = []

    def complete_json(self, system, user):
        self.calls += 1
        self.seen.append(user)
        if not self.script:
            return {"tool_calls": [], "notes": "结束"}
        return self.script.pop(0)


class FakeChat:
    """按 system 提示词内容返回预设 JSON，模拟四次 LLM 调用。

    调用顺序：objects → attribute → spatial → action
    """

    def __init__(self, objects, attributes=None, relations=None, action=None):
        self.objects = objects
        self.attributes = attributes or []
        self.relations = relations or []
        self.action = action or []
        self.calls = []

    def complete_json(self, system, user):
        self.calls.append(system)
        # 用首行标题判断，避免正文里提到的其他技能名造成误判
        head = system.split("\n", 1)[0]
        if "物体清单提取" in head:
            return {"objects": self.objects}
        if "属性约束提取" in head:
            return {"constraints": self.attributes}
        if "空间关系约束提取" in head:
            return {"constraints": self.relations}
        return {"constraints": self.action}


def one_count_constraint_list():
    return [Constraint("c1", Type.COUNT, "one cat", "cat", {"mode": "exact", "n": 1})]


def single_task(ok=True):
    return _traj([_round(0, "a", ok)], "a")


def chase_constraint():
    return Constraint("c1", Type.ACTION, "flamingos chase horse", "flamingos",
                      {"action": "chase", "object": "horse"})


def entity_table():
    return EntityTable([{"entity_id": "e1", "label": "person", "count": 1},
                        {"entity_id": "e2", "label": "robot", "count": 1}])


def existence_constraint(cid="exists", label="object", eid="e1"):
    return Constraint(cid, Type.COUNT, "exists", label, {"mode": "exist", "n": 1}, eid)


def witness_observation(n=1, ambiguous=False):
    return {"scope": "witness", "witnesses": count_observation(n)["instances"], "ambiguous": ambiguous}


def raw_verdict(c, obs, state="satisfied"):
    return {"constraint_id": c.id, "state": state, "score": .8, "observation": obs}


def action_fact(pose, relation="contradicted", roles="supported"):
    return parsed_verdict(action_constraint(), check_observation((roles, pose, relation)), "violated" if relation == "contradicted" or roles == "contradicted" else "satisfied").to_dict()


def record_route(policy, before, after, strategy="pose", parent="a", image="b", regressed=None, verified=True):
    args = {"constraint_id": "c1", "strategy": strategy, "image": parent}
    info = {"verified": verified, "image": image, "before_target": before, "target_verdict": after,
            "target_progress": target_change(before, after), "regressed": regressed or []}
    policy.record_target(args, info)
    return policy.target_routes["c1"]["attempts"][-1]
