import math


def aggregate_cost(trajs):
    trajs = list(trajs)
    keys = ["exec", "calls", "in_tokens", "out_tokens", "secs"]
    result = {}
    for k in keys:
        values = [t.get("ledger", {}).get(k) for t in trajs]
        known = [v for v in values if type(v) in (int, float) and math.isfinite(v) and v >= 0]
        # Totals are observed lower bounds when data is missing; averages remain unknown.
        result[k] = round(sum(known), 4)
        result[k + "_known_n"] = len(known)
        result[k + "_avg"] = round(sum(known) / len(trajs), 6) if trajs and len(known) == len(trajs) else None
    result["token_usage_complete"] = all(t.get("ledger", {}).get("token_usage_complete") is True for t in trajs) if trajs else False
    if not result["token_usage_complete"]:
        result["in_tokens_avg"] = result["out_tokens_avg"] = None
    result["cost_totals_basis"] = "observed_usage_lower_bound_if_incomplete"
    return result
