from __future__ import annotations
"""
The Odds API — free alternative to Pinnacle.
https://the-odds-api.com

Free tier: 500 requests/month (enough for daily use).
Sign up at the-odds-api.com → copy your key → add to .env as ODDS_API_KEY.

Covers: Premier League, La Liga, Bundesliga, Serie A, Ligue 1, Champions League,
        and many more. Returns odds from Pinnacle, Bet365, and others simultaneously.
"""
import httpx
from loguru import logger
from config.settings import settings

BASE_URL = "https://api.the-odds-api.com/v4"

# Sport keys for football competitions
SPORT_KEYS = [
    "soccer_epl",                    # Premier League
    "soccer_spain_la_liga",          # La Liga
    "soccer_germany_bundesliga",     # Bundesliga
    "soccer_italy_serie_a",          # Serie A
    "soccer_france_ligue_one",       # Ligue 1
    "soccer_uefa_champs_league",     # Champions League
    "soccer_uefa_europa_league",     # Europa League
    "soccer_netherlands_eredivisie", # Eredivisie
    "soccer_brazil_campeonato",      # Brazilian Serie A
    "soccer_usa_mls",                # MLS
]


async def get_odds_api_matches(sport_keys: list[str] | None = None) -> list[dict]:
    """
    Fetch upcoming match odds from The Odds API.
    Returns a unified list of matches with odds from multiple bookmakers.
    Free tier: tracks your usage in the response headers.
    """
    key = getattr(settings, "odds_api_key", "")
    if not key:
        logger.warning("No ODDS_API_KEY set — skipping The Odds API")
        return []

    keys = sport_keys or SPORT_KEYS
    all_matches = []

    async with httpx.AsyncClient(timeout=15.0) as client:
        for sport in keys:
            try:
                resp = await client.get(
                    f"{BASE_URL}/sports/{sport}/odds",
                    params={
                        "apiKey":   key,
                        "regions":  "eu",          # European odds format
                        "markets":  "h2h",          # Head-to-head = 1X2
                        "oddsFormat": "decimal",
                        "dateFormat": "iso",
                    },
                )

                # Log remaining quota
                remaining = resp.headers.get("x-requests-remaining", "?")
                used = resp.headers.get("x-requests-used", "?")
                logger.debug(f"Odds API quota: {used} used, {remaining} remaining")

                if resp.status_code == 401:
                    logger.error("Odds API: invalid API key")
                    return []
                if resp.status_code == 429:
                    logger.error("Odds API: quota exceeded for this month")
                    return []

                resp.raise_for_status()
                events = resp.json()

                for event in events:
                    parsed = _parse_odds_api_event(event)
                    if parsed:
                        all_matches.append(parsed)

            except httpx.HTTPStatusError as e:
                logger.error(f"Odds API error for {sport}: {e}")
            except Exception as e:
                logger.error(f"Odds API unexpected error for {sport}: {e}")

    logger.info(f"Odds API: {len(all_matches)} matches fetched")
    return all_matches


def _parse_odds_api_event(event: dict) -> dict | None:
    """Parse a single Odds API event into our normalised match format."""
    try:
        home = event.get("home_team", "")
        away = event.get("away_team", "")
        league = event.get("sport_title", "Unknown")
        match_id = event.get("id", "")
        commence = event.get("commence_time", "")

        if not home or not away or not commence:
            return None

        # Extract odds per bookmaker
        bookmaker_odds: dict[str, dict] = {}
        for bm in event.get("bookmakers", []):
            bm_name = bm.get("key", "")
            for market in bm.get("markets", []):
                if market.get("key") != "h2h":
                    continue
                outcomes = {o["name"]: o["price"] for o in market.get("outcomes", [])}
                home_odd = outcomes.get(home, 0.0)
                away_odd = outcomes.get(away, 0.0)
                if home_odd > 1.0:
                    bookmaker_odds[bm_name] = {
                        "home_win": float(home_odd),
                        "away_win": float(away_odd),
                        "draw": None,  # h2h market in US format has no draw
                    }

        if not bookmaker_odds:
            return None

        # Use Pinnacle if available, otherwise best odds
        preferred = (
            bookmaker_odds.get("pinnacle") or
            bookmaker_odds.get("bet365") or
            list(bookmaker_odds.values())[0]
        )

        # Build per-bookmaker odds list for cross-examination
        return {
            "match_id": match_id,
            "home_team": home,
            "away_team": away,
            "league": league,
            "kick_off": commence,
            "odds": preferred,
            "bookmaker": "odds_api",
            "all_bookmakers": bookmaker_odds,   # for cross_examiner
        }

    except Exception as e:
        logger.debug(f"_parse_odds_api_event: {e}")
        return None


def extract_pinnacle_prob(match_dict: dict) -> dict[str, float] | None:
    """
    Extract Pinnacle's implied probability from an Odds API match dict.
    Returns fair probability (overround removed), or None if Pinnacle not available.
    """
    all_bm = match_dict.get("all_bookmakers", {})
    pin = all_bm.get("pinnacle")
    if not pin or pin["home_win"] <= 1.0:
        return None

    home_imp = 1 / pin["home_win"]
    away_imp = 1 / pin["away_win"]
    draw_imp = 1 / pin["draw"] if pin.get("draw") and pin["draw"] > 1.0 else 0.0

    total = home_imp + away_imp + draw_imp
    if total <= 0:
        return None

    result = {
        "home": round(home_imp / total, 4),
        "away": round(away_imp / total, 4),
    }
    if draw_imp > 0:
        result["draw"] = round(draw_imp / total, 4)
    return result