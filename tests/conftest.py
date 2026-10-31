import json

from src.core.config import Cfg
from tests.fakes import FakeParser
from tests.fakes import FakeGenerator
from tests.fakes import FakeJudge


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
