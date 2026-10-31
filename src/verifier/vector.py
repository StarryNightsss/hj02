"""约束满足度向量：对应提案里的 "constraint satisfaction vector"。

不是单个标量，而是与约束一一对应的有序分量，供排序、验收、回退排名共用。
"""

from dataclasses import dataclass, field

from .state import State, Verdict


@dataclass
class SatisfactionVector:
    entries: list = field(default_factory=list)   # list[Verdict]，顺序与约束一致

    # ---- 构造 ----

    @classmethod
    def from_verdicts(cls, verdicts):
        return cls(list(verdicts))

    @classmethod
    def from_dicts(cls, items):
        return cls([Verdict.from_dict(x) for x in items or []])

    # ---- 查询 ----

    def __len__(self):
        return len(self.entries)

    def __iter__(self):
        return iter(self.entries)

    def __getitem__(self, i):
        return self.entries[i]

    def states(self):
        return [v.state for v in self.entries]

    def scores(self):
        return [v.score for v in self.entries]

    def by_id(self, cid):
        for v in self.entries:
            if v.constraint_id == cid:
                return v
        return None

    # ---- 判定 ----

    def is_empty(self):
        return not self.entries

    def full(self):
        """接受门：全部 satisfied。空向量不算通过。"""
        return bool(self.entries) and all(v.state is State.SAT for v in self.entries)

    def blocking(self):
        """阻塞集 F_t：所有非 satisfied 的分量。"""
        return [v for v in self.entries if v.state is not State.SAT]

    def blocking_ids(self):
        return [v.constraint_id for v in self.blocking()]

    # ---- 打分 ----

    def coverage(self):
        """已满足条数。"""
        return sum(1 for v in self.entries if v.state is State.SAT)

    def coverage_ratio(self):
        return self.coverage() / len(self.entries) if self.entries else 0.0

    def mean_score(self):
        return sum(self.scores()) / len(self.entries) if self.entries else 0.0

    def geomean_score(self):
        """几何平均：任一约束分数为 0 则整体为 0，适合做 prompt 级评分。"""
        import math
        if not self.entries:
            return 0.0
        logs = [math.log(max(v.score, 1e-6)) for v in self.entries]
        return math.exp(sum(logs) / len(logs))

    def to_dicts(self):
        return [v.to_dict() for v in self.entries]
