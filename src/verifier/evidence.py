"""One conservative rule for reusing checked observations, including old records."""


def field(value, key, default=None):
    return value.get(key, default) if isinstance(value, dict) else getattr(value, key, default)


def usable_observation(value):
    if not value or field(value, "observation_status") != "validated":
        return False
    issues = field(value, "issues", [])
    if not issues:
        return True
    # Old count records kept a successfully corrected negative conclusion in
    # issues. Only this provable case is reusable; never pardon other conflicts.
    if set(issues) != {"state_observation_conflict"}:
        return False
    obs = field(value, "observation", {})
    n, target, mode = obs.get("observed_count"), obs.get("expected_count"), obs.get("mode")
    if type(n) is not int or type(target) is not int or obs.get("ambiguous") is not False:
        return False
    mismatch = (mode == "exact" and n != target or mode == "at_least" and n < target
                or mode == "exist" and n == 0)
    state = field(value, "state")
    return mismatch and getattr(state, "value", state) == "violated"
