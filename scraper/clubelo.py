from __future__ import annotations
import httpx
from loguru import logger

CLUBELO_API = "http://api.clubelo.com"


async def get_elo(team_name: str) -> float | None:
    """
    Fetch current ELO rating for a team from clubelo.com.
    Free API, no key required.
    Returns the rating as a float, or None if not found.
    """
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.get(f"{CLUBELO_API}/{team_name.replace(' ', '_')}")
            resp.raise_for_status()
            text = resp.text.strip()

        # CSV format: Club,From,To,Elo
        lines = [l.strip() for l in text.split("\n") if l.strip()]
        if len(lines) < 2:
            return None

        # Last line is the most recent rating
        latest = lines[-1].split(",")
        if len(latest) >= 4:
            return float(latest[3])
        return None

    except Exception as e:
        logger.debug(f"clubelo failed for {team_name}: {e}")
        return None


def elo_win_probability(home_elo: float, away_elo: float,
                         home_advantage: float = 100.0) -> dict[str, float]:
    """
    Convert ELO ratings to win/draw/loss probabilities.
    Home advantage is modelled as +100 ELO.
    Draw probability peaks at even matchups.
    """
    adjusted_home = home_elo + home_advantage
    home_win = 1.0 / (1.0 + 10 ** ((away_elo - adjusted_home) / 400.0))
    draw = 0.26 * (1 - abs(home_win - 0.5) * 1.8)
    draw = max(0.0, min(0.35, draw))
    away_win = max(0.0, 1.0 - home_win - draw)

    total = home_win + draw + away_win
    return {
        "home": round(home_win / total, 4),
        "draw": round(draw / total, 4),
        "away": round(away_win / total, 4),
    }
