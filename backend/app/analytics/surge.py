from typing import Sequence

import numpy as np

WINDOW = 7
BASELINE = 28
MIN_RATIO = 1.5
MIN_Z = 2.0
MIN_RECENT_TOTAL = 50  # posts in the 7-day window; below this, count noise dominates


def surge_stat(values: Sequence[float]) -> dict | None:
    """Detect a jump of the last 7 days over the preceding 28-day baseline.

    The baseline is a least-squares linear trend fitted on the 28 days and
    extrapolated over the next 7, so a steady seasonal ramp is not a surge.
    The expectation is floored at the baseline mean so a falling trend
    cannot manufacture a surge out of a flat week. z is measured against
    the standard error of a 7-day mean of the trend residuals, with a
    Poisson floor (sqrt(expected)) so small integer counts cannot flag.
    A week with fewer than MIN_RECENT_TOTAL posts is never a surge.
    """
    if len(values) < WINDOW + BASELINE:
        return None
    v = np.asarray(values[-(WINDOW + BASELINE):], dtype=np.float64)
    base = v[:BASELINE]
    mean = float(base.mean())
    if mean <= 0:
        return None
    t = np.arange(BASELINE, dtype=np.float64)
    slope, intercept = np.polyfit(t, base, 1)
    resid_sd = max(float((base - (slope * t + intercept)).std(ddof=2)), 0.0)
    future = np.arange(BASELINE, BASELINE + WINDOW, dtype=np.float64)
    expected = max(float((slope * future + intercept).mean()), mean)
    recent = float(v[BASELINE:].mean())
    ratio = recent / expected
    sd = max(resid_sd, float(np.sqrt(expected)))
    z = (recent - expected) / (sd / np.sqrt(WINDOW) + 1e-9)
    enough = recent * WINDOW >= MIN_RECENT_TOTAL
    return {"recent": recent, "baseline": expected, "ratio": ratio, "z": z,
            "is_surge": bool(enough and ratio >= MIN_RATIO and z >= MIN_Z)}
