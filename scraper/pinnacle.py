from __future__ import annotations
import httpx
from loguru import logger
from config.settings import settings
from thefuzz import fuzz

PINNACLE_API = "https://api.pinnacle.com/v1"
SOCCER_SPORT_ID = 29


async def get_pinnacle_odds(league_ids: list[int] | None = None) -> list[dict]:
    """
    Fetch live odds from Pinnacle API.
    Requires a Pinnacle account (free to create, use basic auth).
    Returns list of match dicts with Pinnacle's 1X2 odds.
    """
    if not settings.pinnacle_api_key:
        logger.warning("No PINNACLE_API_KEY set — skipping Pinnacle data")
        return []

    params = {"sportId": SOCCER_SPORT_ID, "oddsFormat": "Decimal"}
    if league_ids:
        params["leagueIds"] = ",".join(map(str, league_ids))

    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.get(
                f"{PINNACLE_API}/odds",
                params=params,
                headers={"Authorization": f"Basic {settings.pinnacle_api_key}"},
            )
            resp.raise_for_status()
            data = resp.json()
    except Exception as e:
        logger.error(f"Pinnacle API error: {e}")
        return []

    matches = []
    for league in data.get("leagues", []):
        for event in league.get("events", []):
            periods = event.get("periods", {})
            full_time = periods.get("num_0")  # Full-time odds
            if not full_time:
                continue

            moneylines = full_time.get("moneyline", {})
            home_odds = moneylines.get("home", 0.0)
            draw_odds = moneylines.get("draw", 0.0)
            away_odds = moneylines.get("away", 0.0)

            if home_odds <= 1.0:
                continue

            matches.append({
                "event_id": event.get("id"),
                "home_team": event.get("home", ""),
                "away_team": event.get("away", ""),
                "league_id": league.get("id"),
                "league_name": league.get("name", ""),
                "odds": {
                    "home_win": float(home_odds),
                    "draw": float(draw_odds) if draw_odds else None,
                    "away_win": float(away_odds),
                },
            })

    logger.info(f"Pinnacle: {len(matches)} matches fetched")
    return matches


def compute_pinnacle_fair_prob(home: float, draw: float | None, away: float) -> dict[str, float]:
    """
    Remove Pinnacle's ~2% margin to get true implied probabilities.
    """
    raw = {"home": 1 / home, "away": 1 / away}
    if draw and draw > 1.0:
        raw["draw"] = 1 / draw
    total = sum(raw.values())
    return {k: round(v / total, 4) for k, v in raw.items()}


def find_pinnacle_match(
    betika_home: str,
    betika_away: str,
    pinnacle_matches: list[dict],
    min_score: int = 80,
) -> dict | None:
    """
    Fuzzy-match a Betika match against Pinnacle's list.
    Uses combined home+away team name similarity.
    """
    best_score = 0
    best_match = None

    for pm in pinnacle_matches:
        home_score = fuzz.partial_ratio(betika_home.lower(), pm["home_team"].lower())
        away_score = fuzz.partial_ratio(betika_away.lower(), pm["away_team"].lower())
        combined = (home_score + away_score) / 2

        if combined > best_score:
            best_score = combined
            best_match = pm

    if best_score >= min_score:
        return best_match

    logger.debug(
        f"No Pinnacle match for '{betika_home} vs {betika_away}' "
        f"(best score: {best_score})"
    )
    return None


def compute_value_gap(betika_prob: float, pinnacle_fair_prob: float) -> float:
    """
    Positive = Betika underestimates the team's chances (value bet).
    Negative = Betika overestimates (no edge, skip).
    """
    return round(pinnacle_fair_prob - betika_prob, 4)
