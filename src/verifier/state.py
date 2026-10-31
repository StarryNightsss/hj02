from dataclasses import dataclass
from enum import Enum


class State(str, Enum):
    SAT = "satisfied"
    UNC = "uncertain"
    VIO = "violated"


@dataclass
class Verdict:
    constraint_id: str
    state: State
    evidence: str = ""
    score: float = 1.0
    region: str = ""

    def to_dict(self):
        return {"constraint_id": self.constraint_id, "state": self.state.value,
                "evidence": self.evidence, "score": self.score, "region": self.region}

    @classmethod
    def from_dict(cls, d):
        try:
            state = State(d.get("state", State.UNC.value))
        except ValueError:
            state = State.UNC
        try:
            score = float(d.get("score", 1.0 if state is State.SAT else 0.0))
        except (TypeError, ValueError):
            score = 1.0 if state is State.SAT else 0.0
        return cls(str(d.get("constraint_id", "")), state,
                   str(d.get("evidence", "")), score, str(d.get("region", "")))
