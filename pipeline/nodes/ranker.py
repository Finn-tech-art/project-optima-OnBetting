from __future__ import annotations
from loguru import logger
from pipeline.state import PipelineState
from core.models import TieredSlip, SlipLeg
from core.enums import MarketType
from core.resource_monitor import monitor
from config.settings import settings


def _selection_score(match) -> float:
    """
    Composite ranking score. Higher = better accumulator candidate.
    Weights: calibrated prob 35%, confirmed edge 25%, historical 20%,
             Pinnacle prob 15%, (1 - risk) 5%.
    """
    outcome = match.recommended_outcome
    prob = match.calibrated_prob.get(outcome, 0.0)
    edge = min(1.0, match.confirmed_edge / 0.15)
    hist = match.historical_win_rate if match.historical_n >= 5 else 0.50
    pin_p = match.pinnacle_prob.get(outcome, 0.0)
    risk_pen = 1.0 - match.risk_score

    return round(
        prob * 0.35 + edge * 0.25 + hist * 0.20 + pin_p * 0.15 + risk_pen * 0.05,
        4,
    )


def _make_leg(match) -> SlipLeg:
    decision = match.market_decision
    outcome = match.recommended_outcome
    odds_val = 1.0
    if match.best_odds:
        if outcome == "home":
            odds_val = match.best_odds.home_win
        elif outcome == "away":
            odds_val = match.best_odds.away_win
        elif outcome == "draw" and match.best_odds.draw:
            odds_val = match.best_odds.draw

    specific = decision.specific_market or decision.market.value.replace("_", " ").title()

    return SlipLeg(
        match_id=match.id,
        home_team=match.home_team,
        away_team=match.away_team,
        league=match.league,
        market=decision.market,
        specific_market=specific,
        odds=round(odds_val, 2),
        calibrated_prob=match.calibrated_prob.get(outcome, 0.0),
        confidence=decision.confidence,
        kick_off=match.kick_off,
    )


def _deduplicate_by_team(legs: list[SlipLeg]) -> list[SlipLeg]:
    """Ensure no team appears twice in the same tier."""
    seen_teams: set[str] = set()
    result = []
    for leg in legs:
        teams = {leg.home_team, leg.away_team}
        if teams & seen_teams:
            continue
        seen_teams.update(teams)
        result.append(leg)
    return result


def _deduplicate_cross_tier(t1, t2, t3) -> tuple:
    """Remove cross-tier duplicates — same team should appear in at most one tier."""
    used: set[str] = set()

    def filter_tier(legs):
        out = []
        for leg in legs:
            teams = {leg.home_team, leg.away_team}
            if teams & used:
                continue
            used.update(teams)
            out.append(leg)
        return out

    t1 = filter_tier(t1)
    t2 = filter_tier(t2)
    t3 = filter_tier(t3)
    return t1, t2, t3


async def ranker(state: PipelineState) -> PipelineState:
    """
    Gate 8 — The Ranker.
    Scores and sorts all market-intelligence-passed matches.
    Builds the tiered 30-game slip.
    """
    monitor.check()
    state.setdefault("ranked", [])
    state.setdefault("slip", None)

    all_matches = state.get("intelligence_passed", [])

    # Score and sort
    for match in all_matches:
        match.selection_score = _selection_score(match)

    ranked = sorted(all_matches, key=lambda m: m.selection_score, reverse=True)
    state["ranked"] = ranked

    if not ranked:
        logger.warning("Ranker: no matches to rank")
        return state

    # Split by market type
    dnb_pool   = [m for m in ranked if m.market_decision and m.market_decision.market == MarketType.DNB]
    over_pool  = [m for m in ranked if m.market_decision and m.market_decision.market == MarketType.OVER_1_5]
    other_pool = [m for m in ranked if m.market_decision and m.market_decision.market in (MarketType.WIN, MarketType.CORNERS)]

    # Build tiers
    t1 = _deduplicate_by_team([_make_leg(m) for m in dnb_pool])[:settings.tier1_dnb_count]
    t2 = _deduplicate_by_team([_make_leg(m) for m in over_pool])[:settings.tier2_over_count]
    t3 = _deduplicate_by_team([_make_leg(m) for m in other_pool])[:settings.tier3_corners_count]
    t1, t2, t3 = _deduplicate_cross_tier(t1, t2, t3)

    # Combined odds
    all_legs = t1 + t2 + t3
    combined_odds = 1.0
    for leg in all_legs:
        combined_odds *= leg.odds
    combined_odds = round(combined_odds, 2)

    slip = TieredSlip(
        tier1_dnb=t1,
        tier2_over=t2,
        tier3_corners_win=t3,
        combined_odds=combined_odds,
        expected_payout=round(settings.stake_per_slip * combined_odds, 2),
        stake=settings.stake_per_slip,
    )

    state["slip"] = slip
    logger.info(
        f"Ranker: slip built — {slip.total_games} legs | "
        f"combined odds {combined_odds:,.0f}x | "
        f"payout KES {slip.expected_payout:,.0f}"
    )
    return state
