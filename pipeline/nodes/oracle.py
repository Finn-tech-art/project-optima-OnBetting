from __future__ import annotations
from loguru import logger
from pipeline.state import PipelineState
from core.models import Match
from core.resource_monitor import monitor
from scraper.normalizer import normalize_match, compute_implied_prob
from config.settings import settings


async def _get_sharp_odds(matches: list[Match]) -> dict[str, dict]:
    """
    Try to get sharp market odds in this priority order:
    1. The Odds API (free, 500/month) — preferred
    2. Pinnacle direct API             — if key available
    3. None                            — Gate 0 becomes a pass-through

    Returns dict keyed by a fuzzy match ID → pinnacle_fair_prob dict
    """
    # Try The Odds API first
    odds_api_key = getattr(settings, "odds_api_key", "")
    if odds_api_key:
        try:
            from scraper.odds_api import get_odds_api_matches, extract_pinnacle_prob
            events = await get_odds_api_matches()
            result = {}
            for event in events:
                pin_prob = extract_pinnacle_prob(event)
                if pin_prob:
                    key = f"{event['home_team'].lower()[:6]}_{event['away_team'].lower()[:6]}"
                    result[key] = {
                        "pinnacle_prob": pin_prob,
                        "source": "odds_api",
                        "home_team": event["home_team"],
                        "away_team": event["away_team"],
                    }
            if result:
                logger.info(f"Oracle: {len(result)} sharp odds from The Odds API")
                return result
        except Exception as e:
            logger.warning(f"Oracle: Odds API failed: {e}")

    # Try Pinnacle direct API
    pinnacle_key = getattr(settings, "pinnacle_api_key", "")
    if pinnacle_key:
        try:
            from scraper.pinnacle import get_pinnacle_odds, compute_pinnacle_fair_prob, find_pinnacle_match
            pinnacle_list = await get_pinnacle_odds()
            if pinnacle_list:
                result = {}
                for m in matches:
                    pm = find_pinnacle_match(m.home_team, m.away_team, pinnacle_list)
                    if pm:
                        odds = pm["odds"]
                        fair = compute_pinnacle_fair_prob(
                            odds["home_win"], odds.get("draw"), odds["away_win"]
                        )
                        key = f"{m.home_team.lower()[:6]}_{m.away_team.lower()[:6]}"
                        result[key] = {
                            "pinnacle_prob": fair,
                            "source": "pinnacle",
                            "home_team": m.home_team,
                            "away_team": m.away_team,
                        }
                logger.info(f"Oracle: {len(result)} sharp odds from Pinnacle")
                return result
        except Exception as e:
            logger.warning(f"Oracle: Pinnacle API failed: {e}")

    logger.warning(
        "Oracle: No sharp market data available "
        "(set ODDS_API_KEY in .env for free Pinnacle-quality odds). "
        "Passing all matches without edge filter."
    )
    return {}


def _fuzzy_lookup(match: Match, sharp_dict: dict) -> dict | None:
    """Try several key formats to find a match in the sharp odds dict."""
    from thefuzz import fuzz

    home_slug = match.home_team.lower()[:6]
    away_slug  = match.away_team.lower()[:6]
    direct_key = f"{home_slug}_{away_slug}"

    if direct_key in sharp_dict:
        return sharp_dict[direct_key]

    # Fuzzy fallback
    best_score = 0
    best_val = None
    for key, val in sharp_dict.items():
        h_score = fuzz.partial_ratio(match.home_team.lower(), val["home_team"].lower())
        a_score = fuzz.partial_ratio(match.away_team.lower(), val["away_team"].lower())
        combined = (h_score + a_score) / 2
        if combined > best_score:
            best_score = combined
            best_val = val

    return best_val if best_score >= 75 else None


async def oracle(state: PipelineState) -> PipelineState:
    """
    Gate 0 — The Oracle.

    Compares Betika's implied probability against a sharp market reference
    (The Odds API → Pinnacle → fallback pass-through).

    Only passes matches where we have a confirmed edge, OR where no sharp
    data is available (in which case all matches pass through to Gate 1).
    """
    monitor.check()
    state.setdefault("oracle_passed", [])
    state.setdefault("errors", [])

    # Normalise raw dicts → Match objects
    raw_matches = state.get("raw_matches", [])
    matches: list[Match] = []
    for raw in raw_matches:
        m = normalize_match(raw)
        if m:
            matches.append(m)
        else:
            state["errors"].append(
                f"Normalizer: rejected {raw.get('home_team','?')} vs {raw.get('away_team','?')}"
            )

    logger.info(f"Oracle: {len(matches)} normalised matches")

    # Get sharp market odds
    sharp_dict = await _get_sharp_odds(matches)

    # No sharp data → pass all matches (Gate 1 still filters by odds range)
    if not sharp_dict:
        state["oracle_passed"] = matches
        logger.info(f"Oracle: pass-through mode — {len(matches)} matches forwarded")
        return state

    passed = []
    for match in matches:
        sharp = _fuzzy_lookup(match, sharp_dict)

        if not sharp:
            state["errors"].append(
                f"Oracle: no sharp reference for '{match.display_name}'"
            )
            continue

        pin_prob = sharp["pinnacle_prob"]
        match.pinnacle_prob = pin_prob

        # Check each outcome for positive edge
        has_edge = False
        for outcome in ["home", "draw", "away"]:
            betika_p = match.implied_prob.get(outcome, 0.0)
            sharp_p  = pin_prob.get(outcome, 0.0)
            if betika_p <= 0 or sharp_p <= 0:
                continue
            gap = round(sharp_p - betika_p, 4)
            if gap >= settings.min_pinnacle_edge:
                match.pinnacle_edge[outcome] = gap
                has_edge = True

        if has_edge:
            match.confirmed_edge = max(match.pinnacle_edge.values())
            passed.append(match)
        else:
            state["errors"].append(
                f"Oracle: no edge on '{match.display_name}' (market efficient)"
            )

    state["oracle_passed"] = passed
    logger.info(
        f"Oracle: {len(passed)}/{len(matches)} passed "
        f"(min edge {settings.min_pinnacle_edge:.1%})"
    )
    return state