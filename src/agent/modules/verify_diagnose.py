"""② 校验与诊断模块。

提案原文：checks constraint satisfaction item by item, outputs a constraint
satisfaction vector, and provides root-cause diagnosis for failed constraints.

两件事：
  check()   → SatisfactionVector（逐条三态 + 分数）
  diagnose()→ Diagnosis[]（只对失败约束做根因归因）
"""

from ...verifier.vector import SatisfactionVector
from ...verifier.observation import repair_target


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

        仅将可修复证据对应的阻塞分量传入诊断器，报告错误保留在原向量。
        """
        if not self.enabled:
            return []
        blocking = [v for v in vector.blocking() if repair_target(v)]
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
