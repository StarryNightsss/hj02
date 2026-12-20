"""B0 / B1 基线。

两个基线都必须严格消耗预定的图像调用次数：
重试只补失败的那一次，不从头上重跑，否则实际花费会超过预算，
和 agent 的等预算对比就失真了。
"""

import time

from ..core.errors import HarnessError, classify
from ..core.execution import bind_executor
from ..core.retry import retry_call
from ..verifier.acceptance import assess
from ..verifier.observation import protocol_blocked
from ..verifier.state import State
from ..verifier.service import VerificationService

RETRY = 2
BACKOFF = 1.5


def _call(fn, ledger, field=None):
    attempt = 0
    def request():
        nonlocal attempt
        attempt += 1
        started = time.perf_counter()
        ledger.record("baseline_attempt_started", attempt=attempt, counter=field)
        try:
            if field:
                getattr(ledger, field)()
            value = fn()
            ledger.record("baseline_attempt_succeeded", attempt=attempt,
                          duration_ms=round((time.perf_counter() - started) * 1000, 3))
            return value
        except Exception as exc:
            ledger.record("baseline_attempt_failed", attempt=attempt, error=classify(exc, "baseline").to_dict(),
                          duration_ms=round((time.perf_counter() - started) * 1000, 3))
            raise
    try:
        return retry_call(request, stage="baseline", attempts=RETRY + 1, delay=BACKOFF), None
    except Exception as exc:
        return None, classify(exc, "baseline")


def run_direct(gen, prompt, ledger):
    """B0：只生成一次。"""
    gen = bind_executor(gen, ledger, 1)
    img, err = _call(lambda: gen.generate(prompt), ledger)
    if err:
        raise HarnessError(str(err), err.code)
    return img


def run_bestofn(gen, judge, prompt, constraints, n, ledger, quality_reviewer=None):
    """B1：最多 n 次图像请求尝试内选择可靠候选；一旦出现完整判定且全部 satisfied
    的候选立即停止采样（提前结束），后续失败不丢弃历史结果。"""
    gen = bind_executor(gen, ledger, n)
    cands = []
    while gen.remaining:
        img, err = _call(lambda: gen.generate(prompt), ledger)
        if err:
            if cands:
                break
            raise HarnessError(str(err), err.code)
        verdicts, verified, accepted = [], False, False
        try:
            verdicts = VerificationService(judge, ledger).verify(img, constraints)
        except Exception as exc:
            ledger.record("candidate_unverified", image=img,
                          error=classify(exc, "judge").to_dict())
        else:
            validation = assess(constraints, verdicts)
            if validation.complete and not protocol_blocked(verdicts):
                verified = True
                accepted = validation.accepted
            else:
                ledger.record("candidate_unverified", image=img, reason=validation.reason)
        sat = sum(1 for v in verdicts if v.state is State.SAT)
        quality = {"status": "not_evaluated"}
        if quality_reviewer and verified:
            quality = quality_reviewer.review(img)
        cands.append({"index": len(cands) + 1, "image": img, "verdicts": verdicts, "satisfied": sat,
                      "quality": quality, "verified": verified})
        if accepted:
            ledger.record("b1_early_stop", image=img, index=len(cands))
            break

    if not cands:
        raise HarnessError("没有生成的可用候选", "verify_failed")
    if quality_reviewer and quality_reviewer.enabled:
        from ..runstate import Round
        from ..verifier.ranking import choose_candidate
        rows = [Round(c["index"], c["image"], [v.to_dict() for v in c["verdicts"]],
                      quality=c["quality"], verified=c["verified"]) for c in cands]
        best, _ = choose_candidate(rows, constraints)
        if best is not None:
            return best.image, cands
    best = max(cands, key=lambda c: (c["verified"], c["satisfied"], -c["index"]))
    return best["image"], cands
