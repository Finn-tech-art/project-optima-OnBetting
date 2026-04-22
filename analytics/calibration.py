from __future__ import annotations
import math
from intelligence.db import IntelligenceDB


def rolling_brier(last_n: int = 50) -> float | None:
    """
    Fetch last N outcomes from SQLite and compute rolling Brier score.
    Brier = mean((predicted_prob - actual)^2). Lower is better. Perfect = 0.
    """
    db = IntelligenceDB()
    return db.get_recent_brier(last_n)


def log_loss(predicted_probs: list[float], actuals: list[int]) -> float:
    """
    Compute log loss: -mean(y*log(p) + (1-y)*log(1-p)).
    actuals: list of 0/1 (1 = correct prediction).
    """
    if not predicted_probs:
        return float("nan")
    eps = 1e-7
    total = 0.0
    for p, y in zip(predicted_probs, actuals):
        p = max(eps, min(1 - eps, p))
        total += y * math.log(p) + (1 - y) * math.log(1 - p)
    return round(-total / len(predicted_probs), 4)


def reliability_buckets(predicted_probs: list[float],
                         actuals: list[int]) -> list[dict]:
    """
    Build calibration curve data: bucket predicted probs into deciles,
    compare mean predicted vs actual win rate in each bucket.
    """
    buckets: dict[int, list] = {i: [] for i in range(10)}

    for p, y in zip(predicted_probs, actuals):
        bucket = min(9, int(p * 10))
        buckets[bucket].append((p, y))

    result = []
    for i, pairs in buckets.items():
        if not pairs:
            continue
        mean_pred = sum(p for p, _ in pairs) / len(pairs)
        mean_act = sum(y for _, y in pairs) / len(pairs)
        result.append({
            "bucket": f"{i * 10}–{(i + 1) * 10}%",
            "mean_predicted": round(mean_pred, 3),
            "actual_rate": round(mean_act, 3),
            "count": len(pairs),
            "calibration_error": round(abs(mean_pred - mean_act), 3),
        })
    return result


def calibration_summary() -> dict:
    """High-level calibration health for the dashboard."""
    brier = rolling_brier(50)
    return {
        "rolling_brier_50": brier,
        "brier_status": (
            "good" if brier is not None and brier < 0.10 else
            "warn" if brier is not None and brier < 0.15 else
            "poor"
        ),
    }
