"""测试替身：不进生产路径，只供 pytest 使用。"""

from src.verifier.state import State, Verdict


class FakeGenerator:
    """按调用次数返回伪 URL，行为与真实适配器接口一致。"""

    def __init__(self):
        self.n = 0

    def _next(self):
        self.n += 1
        return f"fake://img_{self.n}"

    def generate(self, prompt):
        return self._next()

    def edit(self, image_ref, instruction):
        return self._next()


class FakeJudge:
    """按 URL 尾号做确定性判定，ok_every 控制第几张图算满足。"""

    def __init__(self, ok_every=3):
        self.ok_every = ok_every

    def verify(self, image_ref, constraints):
        n = 0
        for ch in reversed(image_ref or ""):
            if ch.isdigit():
                n = int(ch)
                break
        ok = n > 0 and n % self.ok_every == 0
        state = State.SAT if ok else State.VIO
        return [Verdict(c.id, state, "" if ok else "fake 判定未满足",
                        1.0 if ok else 0.0, "") for c in constraints]


class FakeParser:
    def __init__(self, constraints=None):
        from src.data.constraints import Constraint, Type
        self.constraints = constraints or [Constraint("c1", Type.COUNT, "图中存在一个主体")]

    def parse(self, prompt):
        return self.constraints
