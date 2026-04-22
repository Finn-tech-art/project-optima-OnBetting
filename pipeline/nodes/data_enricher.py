from __future__ import annotations
import asyncio
from loguru import logger
from pipeline.state import PipelineState
from core.models import ContextSignals
from core.resource_monitor import monitor
from scraper.understat import get_team_stats
from scraper.clubelo import get_elo, elo_win_probability
from scraper.sofascore import get_event_details, get_lineups, extract_referee, extract_injuries, is_goalkeeper_available
from scraper.open_meteo import get_weather
from intelligence.db import IntelligenceDB


async def _enrich_one(match, db: IntelligenceDB) -> ContextSignals:
    """Gather all signals for a single match concurrently."""

    home, away = match.home_team, match.away_team
    league = match.league

    # Fire all independent lookups concurrently
    (
        home_stats, away_stats,
        home_elo_raw, away_elo_raw,
        weather,
    ) = await asyncio.gather(
        get_team_stats(home, league),
        get_team_stats(away, league),
        get_elo(home),
        get_elo(away),
        get_weather(match.venue or home, match.kick_off),
        return_exceptions=True,
    )

    # Safely unpack — any lookup may have returned an exception
    def safe(val, default):
        return default if isinstance(val, Exception) or val is None else val

    home_stats = safe(home_stats, {})
    away_stats = safe(away_stats, {})
    home_elo = safe(home_elo_raw, 1500.0)
    away_elo = safe(away_elo_raw, 1500.0)
    from core.models import WeatherData
    weather = safe(weather, WeatherData())

    # Corner stats from local DB
    home_corners = db.get_corner_stats(home, is_home=True) or {}
    away_corners = db.get_corner_stats(away, is_home=False) or {}

    # Referee from local DB or SofaScore (skipped if no event ID available yet)
    referee_name = ""
    home_injured, away_injured = [], []
    home_gk_ok, away_gk_ok = True, True

    ctx = ContextSignals(
        # xG
        home_xg_for=home_stats.get("xg_for", 1.2),
        home_xg_against=home_stats.get("xg_against", 1.1),
        away_xg_for=away_stats.get("xg_for", 1.0),
        away_xg_against=away_stats.get("xg_against", 1.2),

        # ELO
        home_elo=home_elo,
        away_elo=away_elo,
        elo_diff=round(home_elo - away_elo, 1),

        # Squad (populated from DB; SofaScore fills in pre-match)
        home_injured=home_injured,
        away_injured=away_injured,
        home_goalkeeper_available=home_gk_ok,
        away_goalkeeper_available=away_gk_ok,

        # Tactical
        home_possession=home_stats.get("possession", 50.0),
        away_possession=away_stats.get("possession", 50.0),
        home_deep_completions=home_stats.get("deep_completions", 6.0),
        away_deep_completions=away_stats.get("deep_completions", 6.0),
        home_ppda=home_stats.get("ppda", 10.0),
        away_ppda=away_stats.get("ppda", 10.0),
        home_shots_for=home_stats.get("shots_for", 12.0),
        away_shots_for=away_stats.get("shots_for", 10.0),

        # Corners
        home_corners_for=home_corners.get("avg_corners_for", 5.0),
        home_corners_against=home_corners.get("avg_corners_against", 4.5),
        away_corners_for=away_corners.get("avg_corners_for", 4.0),
        away_corners_against=away_corners.get("avg_corners_against", 5.0),

        # Environmental
        weather=weather,
        referee_name=referee_name,
    )

    # Build context summary for Qdrant embedding
    ctx.context_summary = (
        f"{home} vs {away} in {league}. "
        f"ELO diff: {ctx.elo_diff:+.0f}. "
        f"Home xG: {ctx.home_xg_for:.2f} for / {ctx.home_xg_against:.2f} against. "
        f"Away xG: {ctx.away_xg_for:.2f} for / {ctx.away_xg_against:.2f} against. "
        f"Home possession: {ctx.home_possession:.0f}%. "
        f"Weather: {ctx.weather.condition}."
    )

    # ELO-based model probability
    elo_probs = elo_win_probability(home_elo, away_elo)
    match.model_prob = elo_probs

    return ctx


async def data_enricher(state: PipelineState) -> PipelineState:
    """
    Gate 3 — The Data Enricher.
    Attaches full ContextSignals to every cross-examined match.
    """
    monitor.check()
    state.setdefault("enriched", [])

    db = IntelligenceDB()
    matches = state.get("cross_passed", [])

    sem = asyncio.Semaphore(monitor.current_concurrency)

    async def bounded_enrich(match):
        async with sem:
            try:
                match.context = await _enrich_one(match, db)
                return match
            except Exception as e:
                logger.error(f"DataEnricher failed for '{match.display_name}': {e}")
                state["errors"].append(f"DataEnricher: {match.display_name} — {e}")
                return None

    results = await asyncio.gather(*[bounded_enrich(m) for m in matches])
    state["enriched"] = [m for m in results if m is not None]
    logger.info(f"DataEnricher: {len(state['enriched'])} matches enriched")
    return state
