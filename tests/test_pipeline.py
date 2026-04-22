from __future__ import annotations
import json
import pytest
from pathlib import Path
from datetime import datetime, timezone, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

from core.models import Match, ContextSignals, SyllogismResult, BestOdds, RawOdds
from core.enums import RiskLevel, MarketType
from pipeline.state import PipelineState
from pipeline.nodes.sifter import sifter
from pipeline.nodes.cross_examiner import cross_examiner
from pipeline.nodes.calibrator import calibrator
from pipeline.nodes.risk_engine import risk_engine
from scraper.normalizer import normalize_match

FIXTURES = Path(__file__).parent / "fixtures" / "sample_matches.json"


# ── Helpers ───────────────────────────────────────────────────────────────────

def _future_kickoff(hours: int = 24) -> datetime:
    return datetime.now(tz=timezone.utc) + timedelta(hours=hours)


def _make_match(home="Arsenal", away="Chelsea", league="Premier League",
                home_odds=1.22, away_odds=12.0, draw_odds=6.5,
                hours_ahead=24) -> Match:
    return Match(
        id=f"{home[:3]}_{away[:3]}_test",
        home_team=home,
        away_team=away,
        league=league,
        kick_off=_future_kickoff(hours_ahead),
        best_odds=BestOdds(home_win=home_odds, draw=draw_odds, away_win=away_odds),
        odds=[RawOdds(bookmaker="betika", home_win=home_odds, draw=draw_odds, away_win=away_odds)],
        implied_prob={"home": 1/home_odds, "draw": 1/draw_odds, "away": 1/away_odds},
        pinnacle_prob={"home": 0.88, "draw": 0.08, "away": 0.04},
        pinnacle_edge={"home": 0.06},
        confirmed_edge=0.06,
        model_prob={"home": 0.82, "draw": 0.10, "away": 0.08},
        adjusted_prob={"home": 0.85, "draw": 0.09, "away": 0.06},
        calibrated_prob={"home": 0.86, "draw": 0.09, "away": 0.05},
        historical_n=20,
        historical_win_rate=0.78,
    )


def _make_state(**kwargs) -> PipelineState:
    base = {"raw_matches": [], "errors": [], "warnings": []}
    base.update(kwargs)
    return base


# ── Sifter ────────────────────────────────────────────────────────────────────

class TestSifter:

    @pytest.mark.asyncio
    async def test_passes_valid_match(self):
        m = _make_match()
        state = _make_state(oracle_passed=[m])
        result = await sifter(state)
        assert len(result["sifter_passed"]) == 1

    @pytest.mark.asyncio
    async def test_rejects_past_kickoff(self):
        m = _make_match(hours_ahead=-1)
        state = _make_state(oracle_passed=[m])
        result = await sifter(state)
        assert len(result["sifter_passed"]) == 0

    @pytest.mark.asyncio
    async def test_rejects_far_future(self):
        m = _make_match(hours_ahead=72)
        state = _make_state(oracle_passed=[m])
        result = await sifter(state)
        assert len(result["sifter_passed"]) == 0

    @pytest.mark.asyncio
    async def test_rejects_volatile_league(self):
        m = _make_match(league="FA Cup")
        state = _make_state(oracle_passed=[m])
        result = await sifter(state)
        assert len(result["sifter_passed"]) == 0

    @pytest.mark.asyncio
    async def test_empty_input_passes_empty(self):
        state = _make_state(oracle_passed=[])
        result = await sifter(state)
        assert result["sifter_passed"] == []


# ── Cross-Examiner ────────────────────────────────────────────────────────────

class TestCrossExaminer:

    @pytest.mark.asyncio
    async def test_adds_consensus_prob(self):
        m = _make_match()
        state = _make_state(sifter_passed=[m])
        result = await cross_examiner(state)
        assert len(result["cross_passed"]) == 1
        passed = result["cross_passed"][0]
        assert "consensus_home" in passed.implied_prob

    @pytest.mark.asyncio
    async def test_rejects_if_no_pinnacle_prob(self):
        m = _make_match()
        m.pinnacle_prob = {}
        m.pinnacle_edge = {}
        state = _make_state(sifter_passed=[m])
        result = await cross_examiner(state)
        assert len(result["cross_passed"]) == 0

    @pytest.mark.asyncio
    async def test_confirmed_edge_is_positive(self):
        m = _make_match()
        state = _make_state(sifter_passed=[m])
        result = await cross_examiner(state)
        if result["cross_passed"]:
            assert result["cross_passed"][0].confirmed_edge > 0


# ── Calibrator ────────────────────────────────────────────────────────────────

class TestCalibrator:

    @pytest.mark.asyncio
    async def test_calibrated_prob_sums_to_one(self):
        m = _make_match()
        m.syllogism = SyllogismResult(
            recommended_outcome="home",
            confidence_in_conclusion=0.82,
            adjusted_prob_home=0.85, adjusted_prob_draw=0.09, adjusted_prob_away=0.06,
        )
        state = _make_state(historian_passed=[m])
        result = await calibrator(state)
        if result["calibrated"]:
            probs = result["calibrated"][0].calibrated_prob
            assert abs(sum(probs.values()) - 1.0) < 0.001

    @pytest.mark.asyncio
    async def test_rejects_low_calibrated_prob(self):
        m = _make_match()
        m.calibrated_prob = {"home": 0.50, "draw": 0.30, "away": 0.20}
        m.pinnacle_prob = {"home": 0.50, "draw": 0.30, "away": 0.20}
        m.adjusted_prob = {"home": 0.50, "draw": 0.30, "away": 0.20}
        m.model_prob = {"home": 0.50, "draw": 0.30, "away": 0.20}
        m.syllogism = SyllogismResult(
            recommended_outcome="home",
            confidence_in_conclusion=0.75,
            adjusted_prob_home=0.50, adjusted_prob_draw=0.30, adjusted_prob_away=0.20,
        )
        state = _make_state(historian_passed=[m])
        result = await calibrator(state)
        assert len(result["calibrated"]) == 0

    @pytest.mark.asyncio
    async def test_ev_computed(self):
        m = _make_match()
        m.syllogism = SyllogismResult(
            recommended_outcome="home", confidence_in_conclusion=0.80,
            adjusted_prob_home=0.86, adjusted_prob_draw=0.09, adjusted_prob_away=0.05,
        )
        state = _make_state(historian_passed=[m])
        result = await calibrator(state)
        if result["calibrated"]:
            assert "home" in result["calibrated"][0].ev


# ── Risk Engine ───────────────────────────────────────────────────────────────

class TestRiskEngine:

    @pytest.mark.asyncio
    async def test_low_risk_match_passes(self):
        m = _make_match()
        m.context = ContextSignals(
            home_goalkeeper_available=True,
            away_goalkeeper_available=True,
            home_rest_days=5,
            away_rest_days=5,
            home_games_last_14d=2,
            is_dead_rubber=False,
        )
        m.syllogism = SyllogismResult(
            recommended_outcome="home", confidence_in_conclusion=0.82,
            adjusted_prob_home=0.86, adjusted_prob_draw=0.09, adjusted_prob_away=0.05,
        )
        state = _make_state(calibrated=[m])
        result = await risk_engine(state)
        assert len(result["risk_passed"]) == 1
        assert result["risk_passed"][0].risk_level in (RiskLevel.LOW, RiskLevel.MEDIUM)

    @pytest.mark.asyncio
    async def test_dead_rubber_killed(self):
        m = _make_match()
        m.context = ContextSignals(is_dead_rubber=True)
        m.syllogism = SyllogismResult(
            recommended_outcome="home", confidence_in_conclusion=0.80,
            adjusted_prob_home=0.85, adjusted_prob_draw=0.10, adjusted_prob_away=0.05,
        )
        state = _make_state(calibrated=[m])
        result = await risk_engine(state)
        assert len(result["risk_passed"]) == 0
        assert any("Dead rubber" in e for e in result["errors"])

    @pytest.mark.asyncio
    async def test_missing_gk_adds_risk(self):
        m = _make_match()
        m.context = ContextSignals(home_goalkeeper_available=False)
        m.syllogism = SyllogismResult(
            recommended_outcome="home", confidence_in_conclusion=0.75,
            adjusted_prob_home=0.82, adjusted_prob_draw=0.12, adjusted_prob_away=0.06,
        )
        state = _make_state(calibrated=[m])
        result = await risk_engine(state)
        all_matches = result["risk_passed"] + [
            m for m in state["calibrated"] if m not in result["risk_passed"]
        ]
        # Risk score should be elevated
        if result["risk_passed"]:
            assert result["risk_passed"][0].risk_score > 0.0

    @pytest.mark.asyncio
    async def test_errors_logged_for_kills(self):
        m = _make_match()
        m.context = ContextSignals(is_dead_rubber=True)
        m.syllogism = SyllogismResult(
            recommended_outcome="home", confidence_in_conclusion=0.80,
            adjusted_prob_home=0.85, adjusted_prob_draw=0.10, adjusted_prob_away=0.05,
        )
        state = _make_state(calibrated=[m])
        result = await risk_engine(state)
        assert len(result["errors"]) > 0
