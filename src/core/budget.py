"""任务级预算：先预占、再执行，超限直接抛错，而不是事后统计。"""

from dataclasses import dataclass, field

from .errors import BudgetExceeded


@dataclass
class RunBudget:
    max_exec: int = 8
    max_calls: int = 40
    max_tokens: int = 200000
    exec: int = 0
    calls: int = 0
    in_tokens: int = 0
    out_tokens: int = 0
    events: list = field(default_factory=list)

    # ---- 预占 ----

    def reserve_exec(self):
        if self.exec >= self.max_exec:
            raise BudgetExceeded(f"图像模型执行预算已用完（{self.max_exec} 次）", "exec_budget")
        self.exec += 1

    def reserve_call(self):
        if self.calls >= self.max_calls:
            raise BudgetExceeded(f"模型调用预算已用完（{self.max_calls} 次）", "call_budget")
        if self.token_used >= self.max_tokens:
            raise BudgetExceeded(f"Token 预算已用完（{self.max_tokens}）", "token_budget")
        self.calls += 1

    def add_usage(self, usage):
        usage = usage or {}
        self.in_tokens += int(usage.get("prompt_tokens", 0) or 0)
        self.out_tokens += int(usage.get("completion_tokens", 0) or 0)

    # ---- 查询 ----

    @property
    def token_used(self):
        return self.in_tokens + self.out_tokens

    @property
    def exec_left(self):
        return max(self.max_exec - self.exec, 0)

    @property
    def exhausted(self):
        return self.exec >= self.max_exec

    def record(self, event, stage="", **details):
        self.events.append({"event": event, "stage": stage, "exec": self.exec,
                            "calls": self.calls, **details})

    def summary(self):
        return {"exec": self.exec, "calls": self.calls, "in_tokens": self.in_tokens,
                "out_tokens": self.out_tokens,
                "max_exec": self.max_exec, "max_calls": self.max_calls}
