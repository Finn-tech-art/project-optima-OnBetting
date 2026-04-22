from __future__ import annotations
from loguru import logger
from pipeline.state import PipelineState
from core.enums import RiskLevel
from core.resource_monitor import monitor
from config.settings import settings
import yaml
from pathlib import Path

_VOLATILE: set[str] = set()


def _load_volatile() -> set[str]:
    global _VOLATILE
    if not _VOLATILE:
        p = Path("config/leagues.yaml")
        if p.exists():
            with open(p) as f:
                cfg = yaml.safe_load(f)
            _VOLATILE = set(cfg.get("volatile_leagues", []))
    return _VOLATILE


def _score_match(match, all_matches: list) -> tuple[float, list[str]]:
    score = 0.0
    flags = []
    ctx = match.context

    # Low data penalty
    if match.historical_n < 10:
        score += 0.30
        flags.append(f"Low historical data (n={match.historical_n})")

    # Volatile competition
    if match.league in _load_volatile():
        score += 0.30
        flags.append(f"Volatile competition: {match.league}")

    # Dead rubber — automatic kill
    if ctx and ctx.is_dead_rubber:
        score += 1.0
        flags.append("Dead rubber — squad rotation certain")
        return min(1.0, score), flags

    # Cup final imminent
    if ctx and ctx.days_to_cup_final is not None and ctx.days_to_cup_final <= 4:
        score += 0.60
        flags.append(f"Cup final in {ctx.days_to_cup_final}d — rotation risk")

    # European game imminent
    if ctx and ctx.days_to_european_game is not None and ctx.days_to_european_game <= 3:
        score += 0.35
        flags.append(f"European game in {ctx.days_to_european_game}d")

    # Fixture congestion
    if ctx and ctx.home_games_last_14d >= 4:
        score += 0.20
        flags.append(f"Home team: {ctx.home_games_last_14d} games in 14 days")

    # Short rest
    if ctx and ctx.home_rest_days <= 2:
        score += 0.20
        flags.append(f"Home team only {ctx.home_rest_days}d rest")

    # Missing goalkeeper
    outcome = match.recommended_outcome
    if ctx and not ctx.home_goalkeeper_available and outcome == "home":
        score += 0.20
        flags.append("Home GK unavailable — backed team missing keeper")
    if ctx and not ctx.away_goalkeeper_available and outcome == "away":
        score += 0.20
        flags.append("Away GK unavailable — backed team missing keeper")

    # Adverse weather
    if ctx and ctx.weather.is_adverse:
        score += 0.10
        flags.append(f"Adverse weather: {ctx.weather.condition} ({ctx.weather.wind_kmh:.0f}km/h wind)")

    # Wide confidence band (syllogism low confidence)
    if match.syllogism and match.syllogism.confidence_in_conclusion < 0.65:
        score += 0.20
        flags.append(f"LLM low confidence: {match.syllogism.confidence_in_conclusion:.2f}")

    # Correlated team (same team appears in another match in this batch)
    seen_teams = set()
    for m in all_matches:
        if m.id == match.id:
            continue
        seen_teams.update([m.home_team, m.away_team])
    match_teams = {match.home_team, match.away_team}
    if match_teams & seen_teams:
        score += 0.10
        flags.append("Correlated team in another selection")

    return min(1.0, score), flags


def _classify(score: float) -> RiskLevel:
    if score >= settings.dnb_risk_threshold:
        return RiskLevel.DO_NOT_BET
    if score >= 0.50:
        return RiskLevel.HIGH
    if score >= 0.25:
        return RiskLevel.MEDIUM
    return RiskLevel.LOW


async def risk_engine(state: PipelineState) -> PipelineState:
    """
    Gate 7 — The Risk Engine.
    Scores every calibrated match on a 0–1 risk matrix.
    Sets do_not_bet=True for scores above dnb_risk_threshold.
    """
    monitor.check()
    state.setdefault("risk_passed", [])

    all_matches = state.get("calibrated", [])
    passed = []

    for match in all_matches:
        score, flags = _score_match(match, all_matches)
        match.risk_score = round(score, 3)
        match.risk_level = _classify(score)
        match.flags.extend(flags)
        match.do_not_bet = match.risk_level == RiskLevel.DO_NOT_BET

        if match.do_not_bet:
            state["errors"].append(
                f"RiskEngine DNB '{match.display_name}': "
                f"score={score:.2f} | {'; '.join(flags[:2])}"
            )
            continue

        passed.append(match)

    state["risk_passed"] = passed
    logger.info(f"RiskEngine: {len(passed)}/{len(all_matches)} passed")
    return state
