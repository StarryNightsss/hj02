"""按请求尝试预占图像预算，生成和编辑共用同一入口。"""

import time

from .errors import BudgetExceeded, classify


class ImageExecutor:
    def __init__(self, backend, ledger, limit):
        self.backend, self.ledger, self.limit = backend, ledger, int(limit)

    @property
    def remaining(self):
        return max(self.limit - self.ledger.exec, 0)

    def call(self, name, fn, **details):
        """唯一预占入口；包装后端和独立工具共用，绝不事后计费。"""
        if not self.remaining:
            self.ledger.record("image_rejected", operation=name, limit=self.limit,
                               error={"code": "exec_budget"}, **details)
            raise BudgetExceeded("图像请求预算已耗尽（失败尝试也计入）", "exec_budget")
        self.ledger.add_exec()
        started = time.perf_counter()
        attempt = self.ledger.exec
        self.ledger.record("image_started", operation=name, attempt=attempt,
                           limit=self.limit, remaining=self.remaining, **details)
        try:
            result = fn()
            image = result.get("image") if isinstance(result, dict) else result
            if not isinstance(image, str) or not image.strip():
                raise ValueError("图像后端返回空或非法结果")
        except Exception as exc:
            self.ledger.record("image_failed", operation=name, attempt=attempt,
                               duration_ms=round((time.perf_counter() - started) * 1000, 3),
                               error=classify(exc, name).to_dict(), remaining=self.remaining)
            raise
        self.ledger.record("image_succeeded", operation=name, attempt=attempt,
                           duration_ms=round((time.perf_counter() - started) * 1000, 3),
                           output=result, remaining=self.remaining)
        return result

    def _run(self, name, *args):
        return self.call(name, lambda: getattr(self.backend, name)(*args), arguments=list(args))

    def generate(self, prompt):
        return self._run("generate", prompt)

    def edit(self, image, instruction):
        return self._run("edit", image, instruction)


def bind_executor(backend, ledger, allowance):
    """若已经绑定则保留原来的账本和额度，不能嵌套包装或补充预算。"""
    if isinstance(backend, ImageExecutor):
        if backend.ledger is not ledger:
            raise ValueError("图像执行器与任务账本不一致")
        backend.limit = min(backend.limit, ledger.exec + int(allowance))
        return backend
    return ImageExecutor(backend, ledger, ledger.exec + int(allowance))

