"""Bounded request retries; nested callers share one attempt boundary."""

from contextvars import ContextVar
import time

from .errors import classify

_active = ContextVar("request_retry_active", default=False)


def retry_call(fn, *args, stage="request", attempts=3, delay=1.5, on_attempt=None):
    """Retry transient request failures, never an entire experiment.

    An enclosing request boundary owns retries. BudgetExceeded and malformed
    responses are terminal according to the common error classification.
    """
    if attempts < 1:
        raise ValueError("attempts must be positive")
    if _active.get():
        return fn(*args)
    token = _active.set(True)
    try:
        for attempt in range(attempts):
            if on_attempt:
                on_attempt(attempt + 1)
            try:
                return fn(*args)
            except Exception as exc:
                if attempt + 1 == attempts or not classify(exc, stage).retryable:
                    raise
                time.sleep(delay)
    finally:
        _active.reset(token)
