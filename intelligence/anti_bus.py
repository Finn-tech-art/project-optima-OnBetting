from __future__ import annotations


class AntiBusAnalyzer:

    def compute_bus_score(self, home_stats: dict, away_stats: dict) -> float:
        """
        Returns 0.0–1.0. Score > 0.80 = away team likely parking the bus.

        Components:
          possession_gap    (30%): home dominates possession
          xg_per_shot       (35%): home shots are low-quality (from range)
          deep_completions  (25%): home not penetrating final third
          away_ppda         (10%): away team sitting deep, not pressing
        """
        home_poss = home_stats.get("avg_possession", 50.0)
        away_poss = away_stats.get("avg_possession", 50.0)
        poss_gap = home_poss - away_poss

        xg_for = home_stats.get("avg_xg_for", 1.2)
        shots = home_stats.get("avg_shots_for", 12.0)
        xg_per_shot = xg_for / max(shots, 1.0)

        deep = home_stats.get("avg_deep_completions", 6.0)
        ppda = away_stats.get("avg_ppda", 10.0)

        # Normalise each component 0–1
        poss_score  = max(0.0, (poss_gap - 15) / 40)
        qual_score  = max(0.0, (0.14 - xg_per_shot) / 0.10)
        deep_score  = max(0.0, (8.0 - deep) / 8.0)
        ppda_score  = max(0.0, (ppda - 12.0) / 20.0)

        bus = (
            poss_score * 0.30 +
            qual_score * 0.35 +
            deep_score * 0.25 +
            ppda_score * 0.10
        )
        return min(1.0, round(bus, 3))

    def predict_corner_total(self, home_stats: dict, away_stats: dict,
                              bus_score: float) -> dict:
        """
        Estimate expected corner count and recommend a betting line.
        """
        home_c_for  = home_stats.get("avg_corners_for", 5.0)
        away_c_ag   = away_stats.get("avg_corners_against", 5.0)
        away_c_for  = away_stats.get("avg_corners_for", 4.0)
        home_c_ag   = home_stats.get("avg_corners_against", 4.5)

        home_expected = (home_c_for + away_c_ag) / 2 * (1 + bus_score * 0.25)
        away_expected = (away_c_for + home_c_ag) / 2

        total = round(home_expected + away_expected, 1)

        if total >= 11.5:
            line, conf = "Over 9.5 Corners", "high"
        elif total >= 9.5:
            line, conf = "Over 8.5 Corners", "medium"
        elif total >= 8.0:
            line, conf = "Over 7.5 Corners", "low"
        else:
            line, conf = None, "skip"

        return {"expected_total": total, "line": line, "confidence": conf}
