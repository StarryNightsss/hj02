from dataclasses import dataclass, field
from copy import deepcopy
import math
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
    observation: dict = field(default_factory=dict)
    observation_status: str = "legacy"
    issues: list = field(default_factory=list)
    corrections: list = field(default_factory=list)
    state_provided: bool = True

    def to_dict(self):
        return {"constraint_id": self.constraint_id, "state": self.state.value,
                "evidence": self.evidence, "score": self.score, "region": self.region,
                "observation": self.observation, "observation_status": self.observation_status,
                "issues": self.issues, "corrections": self.corrections,
                "state_provided": self.state_provided}

    @classmethod
    def from_dict(cls, d):
        issues = list(d.get("issues", [])) if isinstance(d.get("issues", []), list) else []
        provided = d.get("state_provided", "state" in d)
        provided = provided if type(provided) is bool else True
        try:
            state = State(d.get("state", State.UNC.value))
        except (ValueError, TypeError):
            state = State.UNC
            issues.append("invalid_state")
        invalid_score = isinstance(d.get("score"), bool)
        try:
            score = float(d.get("score", 1.0 if state is State.SAT else 0.0))
        except (TypeError, ValueError, OverflowError):
            score = 0.5
            invalid_score = True
        if invalid_score or not math.isfinite(score) or not 0 <= score <= 1:
            state, score = State.UNC, 0.5
            issues.append("invalid_score")
        return cls(str(d.get("constraint_id", "")), state,
                   str(d.get("evidence", "")), score, str(d.get("region", "")),
                   deepcopy(d["observation"]) if isinstance(d.get("observation"), dict) else {},
                   str(d.get("observation_status", "legacy")), issues,
                   deepcopy(d.get("corrections", [])) if isinstance(d.get("corrections", []), list) else [], provided)
