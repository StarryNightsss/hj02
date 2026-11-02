"""B0 / B1 基线。

两个基线都必须严格消耗预定的图像调用次数：
重试只补失败的那一次，不从头上重跑，否则实际花费会超过预算，
和 agent 的等预算对比就失真了。
"""

import time

from ..core.errors import HarnessError, classify
from ..core.execution import bind_executor
from ..verifier.acceptance import assess
from ..verifier.state import State

RETRY = 2
BACKOFF = 1.5


def _call(fn, ledger, field=None):
    """带回退的调用，重试上限 RETRY 次。每次尝试都记账。"""
    last = None
    for attempt in range(RETRY + 1):
        started = time.perf_counter()
        ledger.record("baseline_attempt_started", attempt=attempt + 1, counter=field)
        try:
            if field:
                getattr(ledger, field)()
            value = fn()
            ledger.record("baseline_attempt_succeeded", attempt=attempt + 1,
                          duration_ms=round((time.perf_counter() - started) * 1000, 3))
            return value, None
        except Exception as e:
            last = classify(e, "baseline")
            ledger.record("baseline_attempt_failed", attempt=attempt + 1,
                          error=last.to_dict(),
                          duration_ms=round((time.perf_counter() - started) * 1000, 3))
            if last.retryable and attempt < RETRY:
                time.sleep(BACKOFF)
                continue
            return None, last
    return None, last


def run_direct(gen, prompt, ledger):
    """B0：只生成一次。"""
    gen = bind_executor(gen, ledger, 1)
    img, err = _call(lambda: gen.generate(prompt), ledger)
    if err:
        raise HarnessError(str(err), err.code)
    return img


def run_bestofn(gen, judge, prompt, constraints, n, ledger, quality_reviewer=None):
    """B1：生成 n 张独立候选，按满足条数挑最高分。

    返回 (选中的图, 全部候选)。总图像调用严格等于 n——
    某个候选失败就原地重试那一个，不会把前面的候选重新生成一遍。
    """
    gen = bind_executor(gen, ledger, n)
    cands = []
    while gen.remaining:
        img, err = _call(lambda: gen.generate(prompt), ledger)
        if err:
            if cands:
                break
            raise HarnessError(str(err), err.code)
        automatic = getattr(getattr(judge, "chat", None), "records_calls", False)
        verdicts, err = _call(lambda: judge.verify(img, constraints), ledger,
                              None if automatic else "add_call")
        if err:
            raise HarnessError(str(err), err.code)
        validation = assess(constraints, verdicts)
        if not validation.complete:
            ledger.record("candidate_unverified", image=img, reason=validation.reason)
            continue
        sat = sum(1 for v in verdicts if v.state is State.SAT)
        quality = quality_reviewer.review(img) if quality_reviewer else {"status": "not_evaluated"}
        cands.append({"index": len(cands) + 1, "image": img, "verdicts": verdicts, "satisfied": sat,
                      "quality": quality})

    if not cands:
        raise HarnessError("没有完整判定的可用候选", "verify_failed")
    if quality_reviewer and quality_reviewer.enabled:
        from ..agent.runstate import Round
        from ..verifier.ranking import choose_candidate
        rows = [Round(c["index"], c["image"], [v.to_dict() for v in c["verdicts"]], quality=c["quality"])
                for c in cands]
        best, _ = choose_candidate(rows, constraints)
        return best.image, cands
    best = max(cands, key=lambda c: (c["satisfied"], -c["index"]))
    return best["image"], cands
