from __future__ import annotations

try:
    from scipy.stats import poisson as _poisson
    _HAS_SCIPY = True
except ImportError:
    _HAS_SCIPY = False
    import math


def _poisson_pmf(k: int, mu: float) -> float:
    if _HAS_SCIPY:
        return float(_poisson.pmf(k, mu))
    return (mu ** k) * (2.718281828 ** -mu) / math.factorial(k)


def _dixon_coles(i: int, j: int, mu: float, nu: float, rho: float = -0.13) -> float:
    """Low-score correction for Poisson football model."""
    if i == 0 and j == 0:
        return 1 - mu * nu * rho
    if i == 0 and j == 1:
        return 1 + mu * rho
    if i == 1 and j == 0:
        return 1 + nu * rho
    if i == 1 and j == 1:
        return 1 - rho
    return 1.0


def compute_over_1_5_probability(
    home_xg_for: float,
    home_xg_against: float,
    away_xg_for: float,
    away_xg_against: float,
) -> float:
    """
    P(total goals >= 2) using Dixon-Coles adjusted Poisson model.

    Expected goals for each team in this specific match:
      home_mu = average of home attack and away defence
      away_mu = average of away attack and home defence

    Applies 1.05 home advantage multiplier to home_mu.
    """
    home_mu = ((home_xg_for + away_xg_against) / 2) * 1.05
    away_mu = (away_xg_for + home_xg_against) / 2

    home_mu = max(0.3, home_mu)
    away_mu = max(0.3, away_mu)

    # P(0-0) + P(1-0) + P(0-1) — all under 1.5 total goals
    p_under = 0.0
    for (hg, ag) in [(0, 0), (1, 0), (0, 1)]:
        p = _poisson_pmf(hg, home_mu) * _poisson_pmf(ag, away_mu)
        p *= _dixon_coles(hg, ag, home_mu, away_mu)
        p_under += max(0.0, p)

    return round(min(0.99, max(0.01, 1.0 - p_under)), 4)


def compute_win_draw_loss(
    home_xg_for: float,
    home_xg_against: float,
    away_xg_for: float,
    away_xg_against: float,
    max_goals: int = 8,
) -> dict[str, float]:
    """Full Poisson model — returns home/draw/away probabilities."""
    home_mu = max(0.3, ((home_xg_for + away_xg_against) / 2) * 1.05)
    away_mu = max(0.3, (away_xg_for + home_xg_against) / 2)

    probs = {"home": 0.0, "draw": 0.0, "away": 0.0}

    for hg in range(max_goals + 1):
        for ag in range(max_goals + 1):
            p = _poisson_pmf(hg, home_mu) * _poisson_pmf(ag, away_mu)
            p *= _dixon_coles(hg, ag, home_mu, away_mu)
            p = max(0.0, p)

            if hg > ag:
                probs["home"] += p
            elif hg == ag:
                probs["draw"] += p
            else:
                probs["away"] += p

    total = sum(probs.values())
    if total > 0:
        probs = {k: round(v / total, 4) for k, v in probs.items()}
    return probs
