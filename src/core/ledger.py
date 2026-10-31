import time


class Ledger:
    """执行记账。budget 存在时由 budget 负责拦截，这里只做累计与耗时。"""

    def __init__(self):
        self.exec = self.calls = self.in_tokens = self.out_tokens = 0
        self.t0 = time.time()

    def add_exec(self, n=1):
        self.exec += n

    def add_call(self, in_t=0, out_t=0):
        self.calls += 1
        self.in_tokens += in_t
        self.out_tokens += out_t

    def add_llm(self, usage):
        usage = usage or {}
        self.add_call(usage.get("prompt_tokens", 0), usage.get("completion_tokens", 0))

    def summary(self):
        return {"exec": self.exec, "calls": self.calls, "in_tokens": self.in_tokens,
                "out_tokens": self.out_tokens, "secs": round(time.time() - self.t0, 2)}
