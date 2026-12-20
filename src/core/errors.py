"""稳定错误码：控制流只看 code，不解析上游原文。"""

from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class AgentError:
    code: str
    stage: str = "tool"
    retryable: bool = False
    terminal: bool = False
    detail: str = ""

    def to_dict(self):
        return asdict(self)

    def __str__(self):
        return f"[{self.stage}] {self.code}" + (f": {self.detail}" if self.detail else "")


class HarnessError(RuntimeError):
    def __init__(self, message, code="harness_error", details=None):
        super().__init__(message)
        self.code = code
        if details is not None:
            self.details = details


class BudgetExceeded(HarnessError):
    def __init__(self, message, code="budget_exceeded"):
        super().__init__(message, code)


def classify(exc: Exception, stage: str = "tool") -> AgentError:
    """把任意异常归到稳定错误码，并给出是否可重试 / 是否终止。"""
    from .llm import ApiError
    from requests.exceptions import Timeout, ConnectionError as RequestsConnectionError
    from requests.exceptions import ChunkedEncodingError, ContentDecodingError

    if isinstance(exc, BudgetExceeded):
        return AgentError(exc.code, stage, terminal=True, detail=str(exc))
    if isinstance(exc, HarnessError):
        return AgentError(exc.code, stage, detail=str(exc))
    if isinstance(exc, ApiError):
        if exc.status in (401, 403):
            return AgentError("auth_denied", stage, terminal=True, detail=exc.message)
        if exc.status == 429:
            return AgentError("rate_limited", stage, terminal=True, detail=exc.message)
        if exc.status and exc.status >= 500:
            return AgentError("upstream_unavailable", stage, retryable=True, detail=exc.message)
        return AgentError("upstream_rejected", stage, detail=exc.message)
    if isinstance(exc, (TimeoutError, ConnectionError, Timeout, RequestsConnectionError)):
        return AgentError("timeout", stage, retryable=True, detail=str(exc))
    if isinstance(exc, (ChunkedEncodingError, ContentDecodingError)):
        return AgentError("transport_error", stage, retryable=True, detail=str(exc))
    if isinstance(exc, ValueError):
        return AgentError("parse_error", stage, detail=str(exc))
    return AgentError("internal_error", stage, terminal=True,
                      detail=f"{type(exc).__name__}: {exc}")
