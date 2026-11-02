import dataclasses
import math
from dataclasses import dataclass, field

from ..core.ledger import Ledger
from ..verifier.ranking import choose_candidate

FAMILY_ORDER = ["count", "spatial", "attribute", "action"]
"""依赖顺序：物体不存在时先别改它的属性，空间关系先于属性。"""


@dataclass
class Round:
    round_no: int
    image: str
    verdicts: list
    action: dict = field(default_factory=dict)
    blocking: list = field(default_factory=list)
    diagnosis: list = field(default_factory=list)
    reason: str = ""
    verified: bool = True
    parent_image: str = ""
    regressed: list = field(default_factory=list)
    target_progress: dict = field(default_factory=dict)
    quality: dict = field(default_factory=lambda: {"status": "not_evaluated"})


@dataclass
class Workspace:
    prompt: str
    constraints: list = field(default_factory=list)
    rewrites: list = field(default_factory=list)
    ledger: Ledger = field(default_factory=Ledger)
    rounds: list = field(default_factory=list)
    accepted: bool = False
    final_image: str = ""
    stop_reason: str = ""
    errors: list = field(default_factory=list)
    rewrite_stats: dict = field(default_factory=dict)
    audits: list = field(default_factory=list)
    tool_history: list = field(default_factory=list)
    current_feedback: dict = field(default_factory=dict)
    selected_round_id: str | None = None
    final_verdicts: list = field(default_factory=list)
    final_validation: dict = field(default_factory=dict)
    selection_notes: dict = field(default_factory=dict)
    transitions: list = field(default_factory=list)
    final_quality: dict = field(default_factory=lambda: {"status": "not_evaluated"})
    provenance: dict = field(default_factory=dict)
    entities: list = field(default_factory=list)
    parse_trace: dict = field(default_factory=dict)
    judge_traces: list = field(default_factory=list)
    atom_count: int | None = None
    budget: int | None = None

    def __post_init__(self):
        if self.ledger is None:
            self.ledger = Ledger()

    def snapshot(self):
        return {"prompt": self.prompt,
                "constraints": [c.to_dict() for c in self.constraints],
                "rewrites": self.rewrites,
                "rounds": [dataclasses.asdict(r) for r in self.rounds],
                "accepted": self.accepted,
                "final_image": self.final_image,
                "stop_reason": self.stop_reason,
                "errors": self.errors,
                "rewrite_stats": self.rewrite_stats,
                "audits": self.audits,
                "tool_history": self.tool_history,
                "current_feedback": self.current_feedback,
                "selected_round_id": self.selected_round_id,
                "final_verdicts": self.final_verdicts,
                "final_validation": self.final_validation,
                "selection_notes": self.selection_notes,
                "transitions": self.transitions,
                "final_quality": self.final_quality,
                "provenance": self.provenance,
                "entities": self.entities,
                "parse_trace": self.parse_trace,
                "judge_traces": self.judge_traces,
                "events": self.ledger.events,
                "ledger": self.ledger.summary()}

    def record_transition(self, image, action, output="", after=None, error="", before=None):
        """An executed action, with its actual source verdicts; never infer by round number."""
        from copy import deepcopy
        source = next((r for r in reversed(self.rounds) if r.image == image and r.verified), None)
        row = {"input_image": image, "action": deepcopy(action), "output_image": output,
               "before": deepcopy(before if before is not None else source.verdicts if source else []),
               "after": deepcopy(after) if after is not None else [],
               "status": "failed" if not output else "verified" if after is not None else "unverified",
               "error": error}
        if after is not None:
            from ..verifier.observation import target_change
            cid = action.get("constraint_id")
            target = lambda values: next((v for v in values if v["constraint_id"] == cid), None)
            row["target_progress"] = target_change(target(row["before"]), target(row["after"])) if cid else {}
            before_sat = {v["constraint_id"] for v in row["before"] if v["state"] == "satisfied"}
            after_sat = {v["constraint_id"] for v in row["after"] if v["state"] == "satisfied"}
            row["regressed"] = sorted(before_sat - after_sat)
        self.transitions.append(row)
        self.ledger.record("action_transition", **row)
        return row

    def coverage(self, round_):
        return sum(1 for v in round_.verdicts if v["state"] == "satisfied")

    def geomean_score(self, round_):
        scores = [max(float(v.get("score", 0.0)), 1e-6) for v in round_.verdicts]
        return math.exp(sum(math.log(s) for s in scores) / len(scores)) if scores else 0.0

    def best_round(self):
        """full coverage → 剩余族优先级 → 平均分 → 更早候选（平手取早）。"""
        if not self.rounds:
            self.selection_notes = {"reason": "no_verified_complete_candidate", "quality": "not_evaluated"}
            return None

        constraints = self.constraints or [{"id": cid} for cid in sorted({
            v["constraint_id"] for r in self.rounds for v in r.verdicts})]
        best, self.selection_notes = choose_candidate(self.rounds, constraints)
        return best

    def best_rewrite(self):
        """优先没用过的改写，其次按历史得分。"""
        if not self.rewrites:
            return ""
        unused = [r for r in self.rewrites if self.rewrite_stats.get(r, {}).get("uses", 0) == 0]
        if unused:
            return unused[0]
        return max(self.rewrites,
                   key=lambda r: self.rewrite_stats.get(r, {}).get("avg", 0.0))

    def record_rewrite(self, rewrite, score):
        if not rewrite:
            return
        st = self.rewrite_stats.setdefault(rewrite, {"uses": 0, "avg": 0.0})
        st["uses"] += 1
        st["avg"] = round((st["avg"] * (st["uses"] - 1) + score) / st["uses"], 4)
