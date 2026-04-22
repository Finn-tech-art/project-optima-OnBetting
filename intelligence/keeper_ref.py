from __future__ import annotations
from config.settings import settings


class KeeperRefAnalyzer:

    def keeper_adjustment(self, home_psxg_pm: float, away_psxg_pm: float,
                           recommended_outcome: str) -> float:
        """
        Adjust probability based on OPPONENT keeper's PSxG+/-.
        Negative PSxG+/- = elite keeper (saving more than expected).
        Positive PSxG+/- = poor keeper (conceding more than expected).
        """
        # Which keeper is the opponent of the backed team?
        opponent_psxg = away_psxg_pm if recommended_outcome == "home" else home_psxg_pm

        if opponent_psxg > 0.30:    # Bad keeper
            return +0.04
        if opponent_psxg > 0.15:    # Below average
            return +0.02
        if opponent_psxg < -0.30:   # Elite keeper
            return -0.04
        if opponent_psxg < -0.15:   # Above average
            return -0.02
        return 0.0

    def referee_adjustment(self, referee: dict | None,
                            favourite_is_home: bool) -> float:
        """
        Apply referee home bias if historically significant.
        Threshold: home_win_rate > 55% (natural baseline ≈ 47%).
        """
        if not referee or referee.get("games", 0) < 10:
            return 0.0

        home_win_rate = referee.get("home_win_rate", 0.47)
        avg_penalties = referee.get("avg_penalties", 0.25)

        adj = 0.0
        if home_win_rate > settings.referee_home_bias_threshold and favourite_is_home:
            bias_strength = (home_win_rate - 0.50) / 0.20
            adj += 0.035 * bias_strength

        if avg_penalties > 0.40 and favourite_is_home:
            adj += 0.015

        return round(adj, 4)

    def apply(self, match, keeper_adj: float, ref_adj: float):
        """
        Apply combined adjustment to calibrated_prob, capped at ±8%.
        Re-normalises so probabilities still sum to 1.0.
        """
        if not match.calibrated_prob:
            return match

        total_adj = max(-settings.keeper_adj_cap, min(settings.keeper_adj_cap,
                                                       keeper_adj + ref_adj))
        outcome = match.recommended_outcome
        probs = dict(match.calibrated_prob)
        probs[outcome] = max(0.01, probs.get(outcome, 0.5) + total_adj)

        # Re-normalise
        total = sum(probs.values())
        match.calibrated_prob = {k: round(v / total, 4) for k, v in probs.items()}
        return match
