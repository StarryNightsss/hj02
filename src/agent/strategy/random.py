"""随机策略：消融对照，用来证明规则路由本身有价值。"""

import random

from .base import Action, Decider


class RandomPolicy(Decider):
    name = "random"

    def __init__(self, seed=None):
        self.rng = random.Random(seed)

    def choose(self, ws, verdicts, diagnoses=None):
        bad = [v for v in verdicts if v["state"] != "satisfied"]
        if not bad:
            return Action("accept", reason="全部约束 satisfied")
        v = self.rng.choice(bad)
        return Action(self.rng.choice(["edit", "resample"]), v["constraint_id"],
                      "", "随机策略（消融对照）")
