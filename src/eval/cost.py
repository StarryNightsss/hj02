def aggregate_cost(trajs):
    keys = ["exec", "calls", "in_tokens", "out_tokens", "secs"]
    total = {k: round(sum(t["ledger"].get(k, 0) for t in trajs), 2) for k in keys}
    n = max(len(trajs), 1)
    avg = {f"{k}_avg": round(total[k] / n, 2) for k in keys}
    return {**total, **avg}
