"""② 校验与诊断模块。

提案原文：checks constraint satisfaction item by item, outputs a constraint
satisfaction vector, and provides root-cause diagnosis for failed constraints.

两件事：
  check()   → SatisfactionVector（逐条三态 + 分数）
  diagnose()→ Diagnosis[]（只对失败约束做根因归因）
"""

from ...verifier.vector import SatisfactionVector


class VerifyDiagnoseModule:
    name = "verify_diagnose"

    def __init__(self, judge, diagnoser, enabled=True):
        self.judge = judge
        self.diagnoser = diagnoser
        self.enabled = enabled     # no_diagnose 消融时置 False

    def check(self, image_ref, constraints):
        """逐条校验，返回满足度向量。"""
        verdicts = self.judge.verify(image_ref, constraints)
        return SatisfactionVector.from_verdicts(verdicts)

    def diagnose(self, vector, constraints, history=()):
        """只对失败分量做根因诊断；全满足时返回空。

        传给诊断器的是阻塞分量的判定，诊断器不应再自行过滤。
        """
        if not self.enabled:
            return []
        blocking = vector.blocking()
        if not blocking:
            return []
        blocked = [v.to_dict() for v in blocking]
        diagnosed = self.diagnoser.diagnose(blocked, list(constraints))
        ids = {v["constraint_id"] for v in blocked}
        from ..diagnosis import apply_history
        return apply_history([d for d in diagnosed if d.constraint_id in ids], history)

    def run(self, image_ref, constraints):
        vector = self.check(image_ref, constraints)
        return vector, self.diagnose(vector, constraints)
