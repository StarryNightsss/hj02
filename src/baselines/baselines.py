from ..verifier.state import State


def run_direct(gen, prompt, ledger, on_candidate=None):
    """直接提示：只生成一次。回调拿到 (候选号, 图, 判定)。"""
    img = gen.generate(prompt)
    ledger.add_exec()
    if on_candidate:
        on_candidate(1, img, [])
    return img


def run_bestofn(gen, judge, prompt, constraints, n, ledger, on_candidate=None):
    """等预算 best-of-N：生成 n 张独立候选，按满足条数挑最高分。

    全部候选通过 on_candidate(序号, 图, 判定) 回调留给调用方保存，
    返回值同时给出被选中的序号 —— 选的是第几张本身就是实验结论。
    """
    cands = []
    for i in range(1, n + 1):
        img = gen.generate(prompt)
        ledger.add_exec()
        verdicts = judge.verify(img, constraints)
        ledger.add_call()
        sat = sum(1 for v in verdicts if v.state is State.SAT)
        cands.append({"index": i, "image": img, "verdicts": verdicts, "satisfied": sat})
        if on_candidate:
            on_candidate(i, img, verdicts)

    if not cands:
        return "", []
    best = max(cands, key=lambda c: (c["satisfied"], -c["index"]))
    return best["image"], cands
