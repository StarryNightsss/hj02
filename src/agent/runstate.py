import dataclasses
import math
from dataclasses import dataclass, field

from ..core.ledger import Ledger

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
                "ledger": self.ledger.summary()}

    def coverage(self, round_):
        return sum(1 for v in round_.verdicts if v["state"] == "satisfied")

    def geomean_score(self, round_):
        scores = [max(float(v.get("score", 0.0)), 1e-6) for v in round_.verdicts]
        return math.exp(sum(math.log(s) for s in scores) / len(scores)) if scores else 0.0

    def best_round(self):
        """full coverage → 剩余族优先级 → 平均分 → 更早候选（平手取早）。"""
        if not self.rounds:
            return None

        def key(r):
            sat = self.coverage(r)
            total = max(len(r.verdicts), 1)
            gmean = self.geomean_score(r)
            return (sat / total, gmean, -r.round_no)

        return max(self.rounds, key=key)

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
