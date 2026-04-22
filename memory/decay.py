from __future__ import annotations
import math
from datetime import datetime
from config.settings import settings


def temporal_weight(created_at: datetime | str,
                    lambda_: float | None = None) -> float:
    """
    Exponential decay: weight = exp(-lambda * age_days).
    Recent records weight ~1.0; older records decay toward 0.

    Default lambda from settings.decay_lambda (0.01).
    At lambda=0.01: 30-day-old record = 0.74, 90-day = 0.41, 180-day = 0.17.
    """
    lam = lambda_ if lambda_ is not None else settings.decay_lambda
    if isinstance(created_at, str):
        created_at = datetime.fromisoformat(created_at)
    age_days = max(0.0, (datetime.utcnow() - created_at).total_seconds() / 86_400)
    return round(math.exp(-lam * age_days), 4)
