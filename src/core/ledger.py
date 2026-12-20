import threading
import time


class Ledger:
    """执行记账。budget 存在时由 budget 负责拦截，这里只做累计与耗时。"""

    def __init__(self):
        self.exec = self.calls = self.in_tokens = self.out_tokens = 0
        self.t0 = time.time()
        self.events = []
        self.token_usage_complete = True
        self._lock = threading.RLock()

    def record(self, event, **details):
        with self._lock:
            item = {"seq": len(self.events) + 1, "event": event,
                    "elapsed_ms": round((time.time() - self.t0) * 1000, 3),
                    "image_attempts": self.exec, "llm_calls": self.calls, **details}
            self.events.append(item)
            return item

    def add_exec(self, n=1):
        with self._lock:
            self.exec += n

    def add_call(self, in_t=0, out_t=0):
        with self._lock:
            self.calls += 1
            self.in_tokens += in_t
            self.out_tokens += out_t

    def add_usage(self, usage):
        """Charge one API response's token usage (thread-safe for parallel judges)."""
        with self._lock:
            if not usage or any(type(usage.get(k)) is not int
                                for k in ("prompt_tokens", "completion_tokens")):
                self.token_usage_complete = False
            for field, key in (("in_tokens", "prompt_tokens"), ("out_tokens", "completion_tokens")):
                value = (usage or {}).get(key)
                if type(value) is int and value >= 0:
                    setattr(self, field, getattr(self, field) + value)
                else:
                    self.token_usage_complete = False

    def add_llm(self, usage):
        usage = usage or {}
        self.add_call(usage.get("prompt_tokens", 0), usage.get("completion_tokens", 0))

    def summary(self):
        with self._lock:
            return {"exec": self.exec, "calls": self.calls, "in_tokens": self.in_tokens,
                    "out_tokens": self.out_tokens, "secs": round(time.time() - self.t0, 2),
                    "token_usage_complete": self.token_usage_complete}
