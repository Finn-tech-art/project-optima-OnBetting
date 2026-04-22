from __future__ import annotations
import json
import pytest
from pathlib import Path
from datetime import datetime, timezone

from scraper.normalizer import normalize_match, compute_implied_prob, build_match_id
from scraper.pinnacle import compute_pinnacle_fair_prob, compute_value_gap, find_pinnacle_match
from scraper.clubelo import elo_win_probability
from intelligence.over_goals import compute_over_1_5_probability, compute_win_draw_loss

FIXTURES = Path(__file__).parent / "fixtures" / "sample_matches.json"


@pytest.fixture
def sample_matches():
    with open(FIXTURES) as f:
        return json.load(f)


# ── Normalizer ────────────────────────────────────────────────────────────────

class TestNormalizer:

    def test_normalize_valid_match(self, sample_matches):
        raw = sample_matches[0]
        match = normalize_match(raw)
        assert match is not None
        assert match.home_team == "Arsenal"
        assert match.away_team == "Crystal Palace"
        assert match.league == "Premier League"
        assert match.best_odds.home_win == 1.22

    def test_normalize_returns_none_on_bad_odds(self):
        bad = {"home_team": "A", "away_team": "B", "league": "L",
               "kick_off": "2025-01-20T20:00:00+00:00",
               "odds": {"home_win": 0.0, "away_win": 1.5}, "bookmaker": "x"}
        assert normalize_match(bad) is None

    def test_normalize_returns_none_on_missing_kickoff(self):
        bad = {"home_team": "A", "away_team": "B", "league": "L",
               "kick_off": "", "odds": {"home_win": 1.3, "away_win": 3.0}, "bookmaker": "x"}
        assert normalize_match(bad) is None

    def test_implied_prob_sums_to_one(self):
        probs = compute_implied_prob(1.22, 6.50, 12.00)
        total = sum(probs.values())
        assert abs(total - 1.0) < 0.001

    def test_implied_prob_values_in_range(self):
        probs = compute_implied_prob(1.22, 6.50, 12.00)
        for p in probs.values():
            assert 0.0 < p < 1.0

    def test_implied_prob_without_draw(self):
        probs = compute_implied_prob(1.30, None, 3.50)
        assert "draw" not in probs
        assert abs(sum(probs.values()) - 1.0) < 0.001

    def test_match_id_format(self):
        ko = datetime(2025, 1, 20, 20, 0, tzinfo=timezone.utc)
        mid = build_match_id("Arsenal", "Chelsea", ko)
        assert "ARS" in mid
        assert "CHE" in mid
        assert "20250120" in mid

    def test_all_fixtures_normalize(self, sample_matches):
        results = [normalize_match(r) for r in sample_matches]
        valid = [r for r in results if r is not None]
        assert len(valid) == len(sample_matches), "All sample fixtures should normalize"


# ── Pinnacle ──────────────────────────────────────────────────────────────────

class TestPinnacle:

    def test_fair_prob_sums_to_one(self):
        probs = compute_pinnacle_fair_prob(1.20, 6.80, 12.00)
        assert abs(sum(probs.values()) - 1.0) < 0.001

    def test_fair_prob_higher_than_implied(self):
        # Removing the margin should make home win prob higher
        raw_home = 1 / 1.20
        fair = compute_pinnacle_fair_prob(1.20, 6.80, 12.00)
        assert fair["home"] > raw_home

    def test_value_gap_positive_when_betika_underprices(self):
        # Betika says 76%, Pinnacle fair says 84%
        betika_implied = 1 / 1.30    # ≈ 0.769
        pinnacle_fair = 0.84
        gap = compute_value_gap(betika_implied, pinnacle_fair)
        assert gap > 0.0

    def test_value_gap_negative_when_betika_overprices(self):
        betika_implied = 1 / 1.15    # ≈ 0.87
        pinnacle_fair = 0.80
        gap = compute_value_gap(betika_implied, pinnacle_fair)
        assert gap < 0.0

    def test_fuzzy_match_finds_exact(self):
        pinnacle_list = [
            {"home_team": "Arsenal", "away_team": "Crystal Palace",
             "odds": {"home_win": 1.18, "draw": 7.0, "away_win": 13.0}}
        ]
        result = find_pinnacle_match("Arsenal", "Crystal Palace", pinnacle_list)
        assert result is not None
        assert result["home_team"] == "Arsenal"

    def test_fuzzy_match_handles_typos(self):
        pinnacle_list = [
            {"home_team": "Manchester City", "away_team": "Chelsea",
             "odds": {"home_win": 1.40, "draw": 4.50, "away_win": 7.50}}
        ]
        result = find_pinnacle_match("Man City", "Chelsea", pinnacle_list)
        assert result is not None

    def test_fuzzy_match_returns_none_for_unrelated(self):
        pinnacle_list = [
            {"home_team": "Barcelona", "away_team": "Valencia",
             "odds": {"home_win": 1.30, "draw": 5.0, "away_win": 9.0}}
        ]
        result = find_pinnacle_match("Arsenal", "Crystal Palace", pinnacle_list)
        assert result is None


# ── ELO ───────────────────────────────────────────────────────────────────────

class TestElo:

    def test_elo_probs_sum_to_one(self):
        probs = elo_win_probability(1800, 1600)
        assert abs(sum(probs.values()) - 1.0) < 0.001

    def test_higher_elo_wins_more(self):
        probs = elo_win_probability(1900, 1500)
        assert probs["home"] > probs["away"]

    def test_equal_elo_near_even(self):
        probs = elo_win_probability(1600, 1600)
        # Should be roughly even with home advantage
        assert probs["home"] > probs["away"]
        assert probs["home"] < 0.60   # Not extreme

    def test_home_advantage_applied(self):
        even = elo_win_probability(1500, 1500, home_advantage=0.0)
        with_adv = elo_win_probability(1500, 1500, home_advantage=100.0)
        assert with_adv["home"] > even["home"]


# ── Goals Model ───────────────────────────────────────────────────────────────

class TestGoalsModel:

    def test_over_1_5_range(self):
        p = compute_over_1_5_probability(1.5, 1.2, 1.0, 1.3)
        assert 0.0 < p < 1.0

    def test_high_xg_gives_high_over_prob(self):
        high = compute_over_1_5_probability(2.5, 2.0, 2.0, 2.2)
        low  = compute_over_1_5_probability(0.6, 0.5, 0.4, 0.6)
        assert high > low

    def test_win_draw_loss_sums_to_one(self):
        probs = compute_win_draw_loss(1.5, 1.2, 1.0, 1.3)
        assert abs(sum(probs.values()) - 1.0) < 0.001

    def test_win_draw_loss_values_positive(self):
        probs = compute_win_draw_loss(1.5, 1.2, 1.0, 1.3)
        for v in probs.values():
            assert v >= 0.0
