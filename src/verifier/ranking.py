"""可解释的基础候选排序；不推断未评估画质，不新增判官调用。"""

import math

from .acceptance import assess
from .observation import supported_checks
from .quality import quality_key


def choose_candidate(rounds, constraints):
    eligible = [r for r in rounds if r.verified and r.image and assess(constraints, r.verdicts).complete]
    if not eligible:
        return None, {"reason": "no_verified_complete_candidate", "quality": "not_evaluated"}

    def checks(row):
        return {(v["constraint_id"], key): value for v in row.verdicts
                for key, value in supported_checks(v).items()}

    evidence = [checks(r) for r in eligible]
    common = set.intersection(*(set(c) for c in evidence))
    counts = []
    for r in eligible:
        values = {}
        for v in r.verdicts:
            obs = v.get("observation", {})
            if (v.get("observation_status") == "validated" and obs.get("mode") == "exact"
                    and type(obs.get("observed_count")) is int and type(obs.get("expected_count")) is int):
                values[(v["constraint_id"], obs["expected_count"])] = abs(obs["observed_count"] - obs["expected_count"])
        counts.append(values)
    common_counts = set.intersection(*(set(c) for c in counts))
    evidence_mode = any(v.get("observation_status") == "validated" for r in eligible for v in r.verdicts)
    # Quality only breaks otherwise comparable task outcomes when every member
    # of that cohort has a valid assessment under the same protocol.
    def cohort(r):
        return (assess(constraints, r.verdicts).accepted,
                sum(v["state"] == "satisfied" for v in r.verdicts), len(r.regressed))
    groups = {}
    for r in eligible:
        groups.setdefault(cohort(r), []).append(r)
    comparable = {k: all(quality_key(r.quality) is not None for r in rows)
                  and len({r.quality.get("protocol") for r in rows}) == 1
                  for k, rows in groups.items()}
    details = {}
    for r, observed, distances in zip(eligible, evidence, counts):
        result = assess(constraints, r.verdicts)
        coverage = sum(v["state"] == "satisfied" for v in r.verdicts)
        supported = sum(observed[k] == "supported" for k in common)
        scores = []
        for v in r.verdicts:
            try:
                score = float(v.get("score", 0))
                scores.append(max(min(score, 1), 1e-6) if math.isfinite(score) else 1e-6)
            except (ValueError, TypeError):
                scores.append(1e-6)
        geomean = math.exp(sum(map(math.log, scores)) / len(scores))
        details[id(r)] = {"accepted": result.accepted, "coverage": coverage,
                          "regressions": len(r.regressed), "supported_common_checks": supported,
                          "comparable_check_count": len(common), "geomean": geomean,
                          "comparable_count_distance": sum(distances[k] for k in common_counts),
                          "comparable_count_items": len(common_counts),
                          "quality": r.quality.get("status", "not_evaluated"),
                          "quality_comparable": comparable[cohort(r)],
                          "quality_key": quality_key(r.quality) if comparable[cohort(r)] else (0, 0)}
        details[id(r)]["score_used_as_tiebreaker"] = not evidence_mode

    def key(r):
        d = details[id(r)]
        return (d["accepted"], d["coverage"], -d["regressions"],
                d["quality_key"],
                d["supported_common_checks"], -d["comparable_count_distance"],
                d["geomean"] if not evidence_mode else 0, -r.round_no)

    best = max(eligible, key=key)
    return best, {"reason": "accepted_coverage_retention_comparable_quality_progress_score_then_earlier",
                  "selected_round": best.round_no, **details[id(best)],
                  "candidates": [{"round_no": r.round_no, **details[id(r)]} for r in eligible]}
