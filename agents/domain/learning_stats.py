"""Plain statistics for the learning layer (Document 2, section 2).

No ML and no LLM: a learned threshold is a percentile of history, its
uncertainty is a bootstrap confidence interval, and its stability is checked by
recomputing it on each half of the training window. Everything here is pure and
deterministic for a given random seed, so tests and audits can replay it.
"""
from __future__ import annotations

import math
import random
from typing import Callable, List, Optional, Sequence, Tuple

Statistic = Callable[[Sequence[float]], float]


def percentile(values: Sequence[float], q: float) -> float:
    """Linear-interpolated percentile, q in [0, 100]."""
    if not values:
        raise ValueError("percentile of empty data")
    xs = sorted(values)
    if len(xs) == 1:
        return float(xs[0])
    pos = (len(xs) - 1) * (q / 100.0)
    lo = math.floor(pos)
    hi = math.ceil(pos)
    if lo == hi:
        return float(xs[lo])
    return xs[lo] + (xs[hi] - xs[lo]) * (pos - lo)


def p90(values: Sequence[float]) -> float:
    return percentile(values, 90)


def median(values: Sequence[float]) -> float:
    return percentile(values, 50)


def bootstrap_ci(values: Sequence[float], statistic_fn: Statistic, n_resamples: int = 1000,
                 alpha: float = 0.10, rng: Optional[random.Random] = None) -> Tuple[float, float]:
    """(low, high) of a (1 - alpha) CI, by resampling `values` with replacement.

    Makes no distributional assumption, so it behaves for small means and skewed
    data, unlike the 1 - stddev/mean ratio it replaces.
    """
    if not values:
        raise ValueError("bootstrap of empty data")
    rng = rng or random.Random(0)
    vals = list(values)
    n = len(vals)
    stats: List[float] = sorted(statistic_fn([vals[rng.randrange(n)] for _ in range(n)]) for _ in range(n_resamples))
    lo = stats[int(n_resamples * alpha / 2)]
    hi = stats[min(n_resamples - 1, int(n_resamples * (1 - alpha / 2)))]
    return float(lo), float(hi)


def split_half(values_in_time_order: Sequence[float], statistic_fn: Statistic, n_resamples: int = 500,
               alpha: float = 0.10, tolerance: float = 0.0,
               rng: Optional[random.Random] = None) -> dict:
    """Stage A validation: recompute the statistic on the oldest and newest half.

    Stable when the two halves' CIs overlap (widened by `tolerance`), i.e. the
    candidate is not really a mid-window drift such as a shift-time change.
    """
    vals = list(values_in_time_order)
    mid = len(vals) // 2
    old, new = vals[:mid], vals[mid:]
    if len(old) < 2 or len(new) < 2:
        return {"stable": False, "reason": "too few samples to split"}
    rng = rng or random.Random(1)
    a, b = statistic_fn(old), statistic_fn(new)
    a_lo, a_hi = bootstrap_ci(old, statistic_fn, n_resamples, alpha, rng)
    b_lo, b_hi = bootstrap_ci(new, statistic_fn, n_resamples, alpha, rng)
    overlap = a_lo - tolerance <= b_hi and b_lo - tolerance <= a_hi
    return {"stable": bool(overlap), "older_half": round(a, 2), "newer_half": round(b, 2),
            "older_ci": [round(a_lo, 2), round(a_hi, 2)], "newer_ci": [round(b_lo, 2), round(b_hi, 2)],
            "older_n": len(old), "newer_n": len(new)}
