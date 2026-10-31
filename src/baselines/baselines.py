from ..verifier.state import State


def run_direct(gen, prompt, ledger):
    img = gen.generate(prompt)
    ledger.add_exec()
    return img


def run_bestofn(gen, judge, prompt, constraints, n, ledger):
    best, best_score = None, -1
    for _ in range(n):
        img = gen.generate(prompt)
        ledger.add_exec()
        verdicts = judge.verify(img, constraints)
        ledger.add_call()
        score = sum(1 for v in verdicts if v.state == State.SAT)
        if score > best_score:
            best, best_score = img, score
    return best
