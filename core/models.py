from __future__ import annotations
from pydantic import BaseModel, Field, model_validator
from datetime import datetime
from typing import Optional
from core.enums import RiskLevel, MarketType, ConfidenceTier, CompetitionType


# ── Raw Scrape Data ───────────────────────────────────────────────────────────

class RawOdds(BaseModel):
    bookmaker: str
    home_win: float
    draw: Optional[float] = None
    away_win: float
    fetched_at: datetime = Field(default_factory=datetime.utcnow)


class BestOdds(BaseModel):
    """Best available odds per outcome across all bookmakers."""
    home_win: float
    draw: Optional[float] = None
    away_win: float
    home_bookmaker: str = ""
    draw_bookmaker: str = ""
    away_bookmaker: str = ""


# ── Context Signals ───────────────────────────────────────────────────────────

class WeatherData(BaseModel):
    condition: str = "unknown"   # clear/rain/wind/snow
    wind_kmh: float = 0.0
    rain_mm: float = 0.0
    temperature_c: float = 15.0
    is_adverse: bool = False


class ContextSignals(BaseModel):
    # Form
    home_form: list[str] = Field(default_factory=list)   # ["W","W","D","L","W"]
    away_form: list[str] = Field(default_factory=list)

    # xG
    home_xg_for: float = 0.0
    home_xg_against: float = 0.0
    away_xg_for: float = 0.0
    away_xg_against: float = 0.0

    # ELO
    home_elo: float = 1500.0
    away_elo: float = 1500.0
    elo_diff: float = 0.0

    # Squad
    home_injured: list[str] = Field(default_factory=list)
    away_injured: list[str] = Field(default_factory=list)
    home_suspended: list[str] = Field(default_factory=list)
    away_suspended: list[str] = Field(default_factory=list)
    home_goalkeeper_available: bool = True
    away_goalkeeper_available: bool = True

    # Schedule
    home_rest_days: int = 7
    away_rest_days: int = 7
    home_games_last_14d: int = 0
    away_games_last_14d: int = 0

    # Motivation
    home_league_position: int = 10
    away_league_position: int = 10
    home_points_from_safe: int = 20
    away_points_from_safe: int = 20
    home_title_race: bool = False
    away_title_race: bool = False
    is_dead_rubber: bool = False

    # Tactical
    home_possession: float = 50.0
    away_possession: float = 50.0
    home_deep_completions: float = 6.0
    away_deep_completions: float = 6.0
    home_ppda: float = 10.0
    away_ppda: float = 10.0
    home_shots_for: float = 12.0
    away_shots_for: float = 10.0
    home_corners_for: float = 5.0
    away_corners_for: float = 4.0
    home_corners_against: float = 4.0
    away_corners_against: float = 5.0

    # Environmental
    weather: WeatherData = Field(default_factory=WeatherData)
    travel_km: float = 0.0
    referee_name: str = ""

    # Computed summary for Qdrant embedding
    context_summary: str = ""

    # Cup/European game proximity
    days_to_cup_final: Optional[int] = None
    days_to_european_game: Optional[int] = None
    upcoming_fixture_difficulty: int = 5   # 1-10


# ── Syllogism Output ──────────────────────────────────────────────────────────

class SyllogismResult(BaseModel):
    major_premise: str = ""
    minor_premise_1: str = ""
    minor_premise_2: str = ""
    minor_premise_3: str = ""
    conclusion: str = ""
    confidence_in_conclusion: float = 0.0
    adjusted_prob_home: float = 0.34
    adjusted_prob_draw: float = 0.33
    adjusted_prob_away: float = 0.33
    recommended_outcome: str = "home"
    recommended_market: str = "skip"
    kill_switch: bool = False
    kill_reason: Optional[str] = None
    cot_notes: str = ""


# ── Market Decision ───────────────────────────────────────────────────────────

class MarketDecision(BaseModel):
    market: MarketType = MarketType.SKIP
    specific_market: Optional[str] = None   # e.g. "Over 8.5 Corners"
    confidence: float = 0.0
    reason: str = ""
    probability_with_adjustment: Optional[float] = None
    dnb_true_prob: Optional[float] = None
    expected_corners: Optional[float] = None
    over_1_5_prob: Optional[float] = None


# ── Core Match Model ──────────────────────────────────────────────────────────

class Match(BaseModel):
    id: str                                  # "{home}_{away}_{date}"
    home_team: str
    away_team: str
    league: str
    competition_type: CompetitionType = CompetitionType.LEAGUE
    kick_off: datetime
    venue: str = ""

    # Odds
    odds: list[RawOdds] = Field(default_factory=list)
    best_odds: Optional[BestOdds] = None
    implied_prob: dict[str, float] = Field(default_factory=dict)

    # Pinnacle
    pinnacle_prob: dict[str, float] = Field(default_factory=dict)
    pinnacle_edge: dict[str, float] = Field(default_factory=dict)
    confirmed_edge: float = 0.0

    # Enrichment
    context: Optional[ContextSignals] = None

    # Model outputs
    model_prob: dict[str, float] = Field(default_factory=dict)
    confidence_band: dict[str, tuple[float, float]] = Field(default_factory=dict)
    features_used: list[str] = Field(default_factory=list)
    syllogism: Optional[SyllogismResult] = None

    # Memory / calibration
    historical_n: int = 0
    historical_win_rate: float = 0.5
    adjusted_prob: dict[str, float] = Field(default_factory=dict)
    calibrated_prob: dict[str, float] = Field(default_factory=dict)
    ev: dict[str, float] = Field(default_factory=dict)

    # Intelligence
    bus_score: float = 0.0
    keeper_ref_adjustment: float = 0.0
    over_1_5_prob: float = 0.0
    market_decision: Optional[MarketDecision] = None

    # Risk
    risk_score: float = 0.0
    risk_level: RiskLevel = RiskLevel.MEDIUM
    do_not_bet: bool = False
    flags: list[str] = Field(default_factory=list)
    confidence_tier: ConfidenceTier = ConfidenceTier.STANDARD

    # Ranker
    selection_score: float = 0.0
    consensus_prob: float = 0.0

    created_at: datetime = Field(default_factory=datetime.utcnow)

    @property
    def display_name(self) -> str:
        return f"{self.home_team} vs {self.away_team}"

    @property
    def recommended_outcome(self) -> str:
        if self.syllogism:
            return self.syllogism.recommended_outcome
        if self.calibrated_prob:
            return max(self.calibrated_prob, key=self.calibrated_prob.get)
        return "home"

    @property
    def best_prob(self) -> float:
        if self.calibrated_prob:
            return self.calibrated_prob.get(self.recommended_outcome, 0.0)
        return 0.0


# ── Tiered Slip ───────────────────────────────────────────────────────────────

class SlipLeg(BaseModel):
    match_id: str
    home_team: str
    away_team: str
    league: str
    market: MarketType
    specific_market: str
    odds: float
    calibrated_prob: float
    confidence: float
    kick_off: datetime


class TieredSlip(BaseModel):
    id: str = Field(default_factory=lambda: datetime.utcnow().strftime("%Y%m%d_%H%M%S"))
    tier1_dnb: list[SlipLeg] = Field(default_factory=list)
    tier2_over: list[SlipLeg] = Field(default_factory=list)
    tier3_corners_win: list[SlipLeg] = Field(default_factory=list)
    combined_odds: float = 0.0
    expected_payout: float = 0.0
    stake: float = 2.0
    created_at: datetime = Field(default_factory=datetime.utcnow)

    @property
    def all_legs(self) -> list[SlipLeg]:
        return self.tier1_dnb + self.tier2_over + self.tier3_corners_win

    @property
    def total_games(self) -> int:
        return len(self.all_legs)


# ── Outcome Tracking ──────────────────────────────────────────────────────────

class MatchOutcome(BaseModel):
    prediction_id: str
    match_id: str
    market: MarketType
    predicted_prob: float
    actual_result: str
    was_correct: bool
    brier: float = 0.0
    resolved_at: datetime = Field(default_factory=datetime.utcnow)
