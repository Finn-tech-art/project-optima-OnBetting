from __future__ import annotations
import httpx
from datetime import datetime
from loguru import logger

SOFASCORE_API = "https://api.sofascore.com/api/v1"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Accept": "application/json",
    "Referer": "https://www.sofascore.com/",
}


async def get_scheduled_events(date: datetime | None = None) -> list[dict]:
    """Fetch all football events for a given date."""
    date_str = (date or datetime.utcnow()).strftime("%Y-%m-%d")
    url = f"{SOFASCORE_API}/sport/football/scheduled-events/{date_str}"
    try:
        async with httpx.AsyncClient(headers=HEADERS, timeout=15.0) as client:
            resp = await client.get(url)
            resp.raise_for_status()
            data = resp.json()
            return data.get("events", [])
    except Exception as e:
        logger.error(f"SofaScore scheduled events failed: {e}")
        return []


async def get_lineups(event_id: int) -> dict:
    """Fetch confirmed lineups for an event."""
    url = f"{SOFASCORE_API}/event/{event_id}/lineups"
    try:
        async with httpx.AsyncClient(headers=HEADERS, timeout=10.0) as client:
            resp = await client.get(url)
            resp.raise_for_status()
            return resp.json()
    except Exception as e:
        logger.debug(f"SofaScore lineups failed for event {event_id}: {e}")
        return {}


async def get_event_details(event_id: int) -> dict:
    """Fetch event details including referee."""
    url = f"{SOFASCORE_API}/event/{event_id}"
    try:
        async with httpx.AsyncClient(headers=HEADERS, timeout=10.0) as client:
            resp = await client.get(url)
            resp.raise_for_status()
            return resp.json().get("event", {})
    except Exception as e:
        logger.debug(f"SofaScore event details failed for {event_id}: {e}")
        return {}


def extract_referee(event: dict) -> str:
    """Extract referee name from event dict."""
    ref = event.get("referee") or {}
    return ref.get("name", "")


def extract_injuries(lineups: dict) -> tuple[list[str], list[str]]:
    """
    Extract injured/missing players from lineup data.
    Returns (home_missing, away_missing) as lists of player names.
    """
    home_missing, away_missing = [], []

    for side, missing_list in [("home", home_missing), ("away", away_missing)]:
        for player in lineups.get(f"{side}Team", {}).get("missingPlayers", []):
            name = player.get("name", "")
            if name:
                missing_list.append(name)

    return home_missing, away_missing


def is_goalkeeper_available(lineups: dict, team_side: str) -> bool:
    """
    Check if the starting goalkeeper is available.
    Returns False if GK position is missing from confirmed lineup.
    """
    players = lineups.get(f"{team_side}Team", {}).get("players", [])
    for player in players:
        if player.get("position") == "G":
            return True
    # If lineups confirmed but no GK listed, assume unavailable
    if players:
        return False
    return True  # No lineup data = assume available


async def get_results_for_date(date: datetime | None = None) -> list[dict]:
    """Fetch completed match results for outcome tracking."""
    events = await get_scheduled_events(date)
    return [
        e for e in events
        if e.get("status", {}).get("type") in ("finished", "canceled")
    ]
