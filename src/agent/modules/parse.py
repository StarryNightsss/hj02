"""① 约束解析模块。

输入：自然语言场景描述。
输出：结构化的可逐条校验约束集合，**解析后即冻结**，迭代过程中不再重解析。
"""


class ParseModule:
    name = "parse"

    def __init__(self, parser):
        self.parser = parser

    def run(self, prompt):
        constraints = self.parser.parse(prompt)
        return freeze(constraints)


def freeze(constraints):
    """冻结：返回只读视图，任何人后续改名/修改参数都会抛错。

    实践中约束对象本身仍是普通 dataclass，这里通过约定 + 测试保证：
    harness 只调用一次 parse，之后所有模块只读 constraints。
    """
    return FrozenConstraints(constraints)


class FrozenConstraints(tuple):
    """元组语义的约束集合：可迭代、可索引，但没有 append/remove。"""

    def __new__(cls, items):
        return super().__new__(cls, tuple(items))

    def ids(self):
        return [c.id for c in self]

    def by_id(self, cid):
        for c in self:
            if c.id == cid:
                return c
        return None

    def of_type(self, t):
        return [c for c in self if c.type == t]
