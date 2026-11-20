from typing import Sequence

import numpy as np

WINDOW = 7
BASELINE = 28
MIN_RATIO = 1.5
MIN_Z = 2.0


def surge_stat(values: Sequence[float]) -> dict | None:
    """Compare the mean of the last 7 days with the preceding 28-day baseline."""
    if len(values) < WINDOW + BASELINE:
        return None
    v = np.asarray(values[-(WINDOW + BASELINE):], dtype=np.float64)
    base = v[:BASELINE]
    recent = float(v[BASELINE:].mean())
    mean = float(base.mean())
    if mean <= 0:
        return None
    std = float(base.std())
    ratio = recent / mean
    z = (recent - mean) / (std + 1e-9)
    return {"recent": recent, "baseline": mean, "ratio": ratio, "z": z,
            "is_surge": bool(ratio >= MIN_RATIO and z >= MIN_Z)}
