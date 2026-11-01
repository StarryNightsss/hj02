"""B0 / B1 基线。

两个基线都必须严格消耗预定的图像调用次数：
重试只补失败的那一次，不从头上重跑，否则实际花费会超过预算，
和 agent 的等预算对比就失真了。
"""

import time

from ..core.errors import classify
from ..verifier.state import State

RETRY = 2
BACKOFF = 1.5


def _call(fn, ledger, field):
    """带回退的调用，重试上限 RETRY 次。每次尝试都记账。"""
    last = None
    for attempt in range(RETRY + 1):
        getattr(ledger, field)()
        try:
            return fn(), None
        except Exception as e:
            last = classify(e, "baseline")
            if last.retryable and attempt < RETRY:
                time.sleep(BACKOFF)
                continue
            return None, last
    return None, last


def run_direct(gen, prompt, ledger):
    """B0：只生成一次。"""
    img, err = _call(lambda: gen.generate(prompt), ledger, "add_exec")
    if err:
        raise err
    return img


def run_bestofn(gen, judge, prompt, constraints, n, ledger):
    """B1：生成 n 张独立候选，按满足条数挑最高分。

    返回 (选中的图, 全部候选)。总图像调用严格等于 n——
    某个候选失败就原地重试那一个，不会把前面的候选重新生成一遍。
    """
    cands = []
    for i in range(1, n + 1):
        img, err = _call(lambda: gen.generate(prompt), ledger, "add_exec")
        if err:
            raise err
        verdicts, err = _call(lambda: judge.verify(img, constraints), ledger, "add_call")
        if err:
            raise err
        sat = sum(1 for v in verdicts if v.state is State.SAT)
        cands.append({"index": i, "image": img, "verdicts": verdicts, "satisfied": sat})

    best = max(cands, key=lambda c: (c["satisfied"], -c["index"]))
    return best["image"], cands
