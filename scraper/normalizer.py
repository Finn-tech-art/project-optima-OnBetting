from __future__ import annotations
import uuid
from datetime import datetime, timezone
from typing import Optional
from loguru import logger
from core.models import Match, RawOdds, BestOdds


def compute_implied_prob(home: float, draw: Optional[float],
                          away: float) -> dict[str, float]:
    """Compute overround-adjusted implied probabilities."""
    raw = {"home": 1 / home, "away": 1 / away}
    if draw and draw > 1.0:
        raw["draw"] = 1 / draw
    total = sum(raw.values())
    return {k: round(v / total, 4) for k, v in raw.items()}


def build_match_id(home: str, away: str, kick_off: datetime) -> str:
    date_str = kick_off.strftime("%Y%m%d")
    slug = f"{home[:3]}_{away[:3]}_{date_str}".upper().replace(" ", "_")
    return slug


def normalize_match(raw: dict) -> Optional[Match]:
    """
    Convert a raw scraped dict (from any bookmaker) to a Match object.
    Returns None if required fields are missing.
    """
    try:
        home = raw["home_team"].strip()
        away = raw["away_team"].strip()
        league = raw.get("league", "Unknown").strip()
        odds_data = raw.get("odds", {})

        home_odds = float(odds_data.get("home_win", 0))
        away_odds = float(odds_data.get("away_win", 0))
        draw_odds = odds_data.get("draw")
        if draw_odds:
            draw_odds = float(draw_odds)

        if home_odds <= 1.0 or away_odds <= 1.0:
            return None

        kick_off_str = raw.get("kick_off", "")
        if isinstance(kick_off_str, str):
            kick_off = datetime.fromisoformat(kick_off_str.replace("Z", "+00:00"))
        elif isinstance(kick_off_str, datetime):
            kick_off = kick_off_str
        else:
            return None

        bookmaker = raw.get("bookmaker", "unknown")
        raw_odds = RawOdds(
            bookmaker=bookmaker,
            home_win=home_odds,
            draw=draw_odds,
            away_win=away_odds,
        )

        best = BestOdds(
            home_win=home_odds,
            draw=draw_odds,
            away_win=away_odds,
            home_bookmaker=bookmaker,
            draw_bookmaker=bookmaker if draw_odds else "",
            away_bookmaker=bookmaker,
        )

        implied = compute_implied_prob(home_odds, draw_odds, away_odds)

        return Match(
            id=build_match_id(home, away, kick_off),
            home_team=home,
            away_team=away,
            league=league,
            kick_off=kick_off,
            odds=[raw_odds],
            best_odds=best,
            implied_prob=implied,
        )

    except Exception as e:
        logger.debug(f"normalize_match failed: {e}")
        return None


def merge_bookmaker_odds(match: Match, additional_odds: RawOdds) -> Match:
    """
    Add odds from a second bookmaker and update best_odds.
    """
    match.odds.append(additional_odds)

    # Update best odds
    best = match.best_odds
    if additional_odds.home_win > best.home_win:
        best.home_win = additional_odds.home_win
        best.home_bookmaker = additional_odds.bookmaker
    if additional_odds.away_win and additional_odds.away_win > best.away_win:
        best.away_win = additional_odds.away_win
        best.away_bookmaker = additional_odds.bookmaker
    if additional_odds.draw and (not best.draw or additional_odds.draw > best.draw):
        best.draw = additional_odds.draw
        best.draw_bookmaker = additional_odds.bookmaker

    return match
