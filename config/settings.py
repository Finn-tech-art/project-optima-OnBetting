from __future__ import annotations
from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field
from pathlib import Path


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # ── API Keys ──────────────────────────────────────────────────────────────
    groq_api_key: str = Field(default="", description="Groq API key")
    pinnacle_api_key: str = Field(default="", description="Pinnacle API key (optional)")
    odds_api_key: str = Field(default="", description="The Odds API key (optional, 500 free/month)")
    football_data_api_key: str = Field(default="", description="api.football-data.org key")

    # ── Paths ─────────────────────────────────────────────────────────────────
    qdrant_path: str = Field(default="./data/qdrant_storage")
    sqlite_path: str = Field(default="./data/optima_intelligence.db")

    # ── Scraper ───────────────────────────────────────────────────────────────
    max_concurrent_scrapers: int = Field(default=3)
    page_timeout_ms: int = Field(default=30_000)
    element_timeout_ms: int = Field(default=10_000)

    # ── Pipeline Filters ──────────────────────────────────────────────────────
    min_odds: float = Field(default=1.15)
    max_odds: float = Field(default=1.70)
    min_ev_threshold: float = Field(default=0.03)
    min_pinnacle_edge: float = Field(default=0.02)
    min_syllogizer_confidence: float = Field(default=0.70)
    min_calibrated_prob: float = Field(default=0.72)
    kickoff_window_hours: int = Field(default=48)
    min_bookmaker_count: int = Field(default=2)

    # ── Calibration ───────────────────────────────────────────────────────────
    historical_weight_cap: float = Field(default=0.25)
    pinnacle_base_weight: float = Field(default=0.54)
    syllogism_base_weight: float = Field(default=0.18)
    model_base_weight: float = Field(default=0.18)
    decay_lambda: float = Field(default=0.01)

    # ── Risk ──────────────────────────────────────────────────────────────────
    dnb_risk_threshold: float = Field(default=0.65)
    rotation_kill_threshold: float = Field(default=0.55)
    ram_halt_threshold: float = Field(default=0.85)
    ram_warn_threshold: float = Field(default=0.75)

    # ── Intelligence ──────────────────────────────────────────────────────────
    bus_score_threshold: float = Field(default=0.80)
    keeper_adj_cap: float = Field(default=0.08)
    referee_home_bias_threshold: float = Field(default=0.55)
    over_1_5_min_prob: float = Field(default=0.78)

    # ── Slip Construction ─────────────────────────────────────────────────────
    tier1_dnb_count: int = Field(default=15)
    tier2_over_count: int = Field(default=10)
    tier3_corners_count: int = Field(default=5)
    stake_per_slip: float = Field(default=2.0)
    max_same_league_per_tier: int = Field(default=4)

    # ── LLM ───────────────────────────────────────────────────────────────────
    groq_model: str = Field(default="llama-3.3-70b-versatile")
    llm_max_tokens: int = Field(default=500)
    llm_temperature: float = Field(default=0.1)

    # ── Logging ───────────────────────────────────────────────────────────────
    log_level: str = Field(default="INFO")

    def ensure_data_dirs(self) -> None:
        """Create all required data directories on startup."""
        for path_str in [self.qdrant_path, str(Path(self.sqlite_path).parent)]:
            Path(path_str).mkdir(parents=True, exist_ok=True)


settings = Settings()
