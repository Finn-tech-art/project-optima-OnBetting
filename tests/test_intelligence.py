from __future__ import annotations
import pytest
from core.enums import MarketType
from intelligence.anti_bus import AntiBusAnalyzer
from intelligence.keeper_ref import KeeperRefAnalyzer
from intelligence.volatility_guard import VolatilityGuard
from intelligence.market_selector import calculate_optimal_market
from intelligence.over_goals import compute_over_1_5_probability, compute_win_draw_loss
from intelligence.db import IntelligenceDB
from core.models import Match, ContextSignals, SyllogismResult, BestOdds, RawOdds, MarketDecision
from datetime import datetime, timezone, timedelta


def _future() -> datetime:
    return datetime.now(tz=timezone.utc) + timedelta(hours=24)


def _make_match(cal_home=0.86, cal_draw=0.09, cal_away=0.05) -> Match:
    m = Match(
        id="test_001",
        home_team="Arsenal", away_team="Crystal Palace",
        league="Premier League", kick_off=_future(),
        best_odds=BestOdds(home_win=1.22, draw=6.5, away_win=12.0),
        calibrated_prob={"home": cal_home, "draw": cal_draw, "away": cal_away},
        pinnacle_prob={"home": 0.88, "draw": 0.08, "away": 0.04},
        confirmed_edge=0.06, risk_score=0.15,
    )
    m.syllogism = SyllogismResult(
        recommended_outcome="home", confidence_in_conclusion=0.82,
        adjusted_prob_home=cal_home, adjusted_prob_draw=cal_draw, adjusted_prob_away=cal_away,
    )
    m.context = ContextSignals(is_dead_rubber=False, home_rest_days=5)
    return m


# ── Anti-Bus ──────────────────────────────────────────────────────────────────

class TestAntiBus:
    def setup_method(self):
        self.ab = AntiBusAnalyzer()

    def test_high_bus_score_for_dominant_possession(self):
        home = {"avg_possession": 72.0, "avg_xg_for": 1.1, "avg_shots_for": 18.0,
                "avg_deep_completions": 3.0, "avg_corners_for": 6.0, "avg_corners_against": 3.0}
        away = {"avg_possession": 28.0, "avg_ppda": 28.0,
                "avg_corners_for": 3.0, "avg_corners_against": 6.0}
        score = self.ab.compute_bus_score(home, away)
        assert score >= 0.60, f"Expected high bus score, got {score}"

    def test_low_bus_score_for_open_game(self):
        home = {"avg_possession": 52.0, "avg_xg_for": 1.6, "avg_shots_for": 14.0,
                "avg_deep_completions": 8.0, "avg_corners_for": 5.0, "avg_corners_against": 4.5}
        away = {"avg_possession": 48.0, "avg_ppda": 9.0,
                "avg_corners_for": 4.5, "avg_corners_against": 5.0}
        score = self.ab.compute_bus_score(home, away)
        assert score < 0.50, f"Expected low bus score, got {score}"

    def test_bus_score_in_range(self):
        for poss in [30, 50, 70]:
            home = {"avg_possession": float(poss), "avg_xg_for": 1.2, "avg_shots_for": 12.0,
                    "avg_deep_completions": 5.0, "avg_corners_for": 5.0, "avg_corners_against": 4.0}
            away = {"avg_possession": float(100-poss), "avg_ppda": 12.0,
                    "avg_corners_for": 4.0, "avg_corners_against": 5.0}
            score = self.ab.compute_bus_score(home, away)
            assert 0.0 <= score <= 1.0

    def test_corner_prediction_returns_line(self):
        home = {"avg_corners_for": 7.0, "avg_corners_against": 4.0}
        away = {"avg_corners_for": 4.0, "avg_corners_against": 6.5}
        result = self.ab.predict_corner_total(home, away, bus_score=0.85)
        assert result["line"] is not None
        assert "Corners" in result["line"]

    def test_corner_prediction_skip_on_low_expected(self):
        home = {"avg_corners_for": 3.0, "avg_corners_against": 2.5}
        away = {"avg_corners_for": 2.5, "avg_corners_against": 3.0}
        result = self.ab.predict_corner_total(home, away, bus_score=0.50)
        assert result["confidence"] == "skip"


# ── Keeper-Ref ────────────────────────────────────────────────────────────────

class TestKeeperRef:
    def setup_method(self):
        self.kr = KeeperRefAnalyzer()

    def test_bad_opponent_keeper_boosts_prob(self):
        adj = self.kr.keeper_adjustment(0.05, 0.35, "home")
        assert adj > 0.0

    def test_elite_opponent_keeper_reduces_prob(self):
        adj = self.kr.keeper_adjustment(0.05, -0.35, "home")
        assert adj < 0.0

    def test_average_keeper_no_adjustment(self):
        adj = self.kr.keeper_adjustment(0.0, 0.0, "home")
        assert adj == 0.0

    def test_referee_home_bias_boosts_home(self):
        ref = {"games": 30, "home_win_rate": 0.62, "avg_penalties": 0.20, "avg_yellows": 3.5}
        adj = self.kr.referee_adjustment(ref, favourite_is_home=True)
        assert adj > 0.0

    def test_neutral_referee_no_adjustment(self):
        ref = {"games": 30, "home_win_rate": 0.47, "avg_penalties": 0.20, "avg_yellows": 3.5}
        adj = self.kr.referee_adjustment(ref, favourite_is_home=True)
        assert adj == 0.0

    def test_no_referee_data_returns_zero(self):
        adj = self.kr.referee_adjustment(None, favourite_is_home=True)
        assert adj == 0.0

    def test_apply_caps_at_max(self):
        m = _make_match()
        result = self.kr.apply(m, 0.10, 0.10)  # Total 0.20 — should be capped at 0.08
        probs = result.calibrated_prob
        assert abs(sum(probs.values()) - 1.0) < 0.001
        # Home prob should be capped, not arbitrarily large
        assert probs["home"] <= 0.95


# ── Volatility Guard ──────────────────────────────────────────────────────────

class TestVolatilityGuard:
    def setup_method(self):
        self.vg = VolatilityGuard()

    def _ctx(self, **kwargs) -> ContextSignals:
        defaults = dict(
            home_rest_days=5, home_games_last_14d=2, is_dead_rubber=False,
            days_to_cup_final=None, days_to_european_game=None,
            upcoming_fixture_difficulty=5,
        )
        defaults.update(kwargs)
        return ContextSignals(**defaults)

    def test_healthy_match_no_kill(self):
        m = _make_match()
        ctx = self._ctx()
        result = self.vg.assess(m, ctx)
        assert not result.kill_switch

    def test_dead_rubber_triggers_kill(self):
        m = _make_match()
        ctx = self._ctx(is_dead_rubber=True)
        result = self.vg.assess(m, ctx)
        assert result.kill_switch

    def test_cup_final_imminent_triggers_kill(self):
        m = _make_match()
        ctx = self._ctx(days_to_cup_final=3)
        result = self.vg.assess(m, ctx)
        assert result.kill_switch

    def test_heavy_schedule_raises_score(self):
        m = _make_match()
        clean = self._ctx(home_games_last_14d=2)
        congested = self._ctx(home_games_last_14d=5)
        r_clean = self.vg.assess(m, clean)
        r_congested = self.vg.assess(m, congested)
        assert r_congested.score > r_clean.score


# ── Market Selector ───────────────────────────────────────────────────────────

class TestMarketSelector:

    def _rotation_ok(self):
        from intelligence.volatility_guard import RotationAssessment
        return RotationAssessment(team="Arsenal", score=0.1, kill_switch=False)

    def _rotation_kill(self):
        from intelligence.volatility_guard import RotationAssessment
        return RotationAssessment(team="Arsenal", score=0.8, kill_switch=True,
                                  reasons=["Dead rubber"])

    def test_high_prob_selects_win(self):
        m = _make_match(cal_home=0.92, cal_draw=0.05, cal_away=0.03)
        result = calculate_optimal_market(m, 0.3, 0.0, 0.0, self._rotation_ok(), 0.65)
        assert result.market == MarketType.WIN

    def test_medium_prob_selects_dnb(self):
        m = _make_match(cal_home=0.75, cal_draw=0.15, cal_away=0.10)
        result = calculate_optimal_market(m, 0.3, 0.0, 0.0, self._rotation_ok(), 0.65)
        assert result.market == MarketType.DNB

    def test_high_bus_selects_corners(self):
        m = _make_match(cal_home=0.80, cal_draw=0.12, cal_away=0.08)
        result = calculate_optimal_market(m, 0.85, 0.0, 0.0, self._rotation_ok(), 0.65)
        assert result.market == MarketType.CORNERS

    def test_high_over_prob_selects_over(self):
        m = _make_match(cal_home=0.60, cal_draw=0.25, cal_away=0.15)
        result = calculate_optimal_market(m, 0.2, 0.0, 0.0, self._rotation_ok(), 0.85)
        assert result.market == MarketType.OVER_1_5

    def test_rotation_kill_skips(self):
        m = _make_match()
        result = calculate_optimal_market(m, 0.3, 0.0, 0.0, self._rotation_kill(), 0.65)
        assert result.market == MarketType.SKIP

    def test_dead_rubber_skips(self):
        m = _make_match()
        m.context = ContextSignals(is_dead_rubber=True)
        result = calculate_optimal_market(m, 0.3, 0.0, 0.0, self._rotation_ok(), 0.65)
        assert result.market == MarketType.SKIP
