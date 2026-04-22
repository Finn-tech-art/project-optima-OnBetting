from __future__ import annotations
"""
Free football data sources — NO API KEY required for any of these.

Sources used:
  1. football-data.co.uk — free CSV downloads of historical results
  2. OpenLigaDB           — free REST API, no key, covers German football well
  3. SofaScore            — free public endpoints (already in sofascore.py)
  4. FBRef via scraping   — comprehensive stats, no key

For api.football-data.org (if you want to use it):
  → Free tier with key: register at https://www.football-data.org/client/register
  → Provides 10 calls/min, covers top leagues, fixtures, standings
  → Optional — system works without it
"""
import httpx
import csv
import io
from loguru import logger
from config.settings import settings

# ── Option A: football-data.co.uk (free CSVs, no key) ────────────────────────
# Historical season data in CSV format

FDCO_LEAGUE_URLS = {
    "Premier League":  "https://www.football-data.co.uk/mmz4281/2425/E0.csv",
    "Championship":    "https://www.football-data.co.uk/mmz4281/2425/E1.csv",
    "La Liga":         "https://www.football-data.co.uk/mmz4281/2425/SP1.csv",
    "Bundesliga":      "https://www.football-data.co.uk/mmz4281/2425/D1.csv",
    "Serie A":         "https://www.football-data.co.uk/mmz4281/2425/I1.csv",
    "Ligue 1":         "https://www.football-data.co.uk/mmz4281/2425/F1.csv",
    "Eredivisie":      "https://www.football-data.co.uk/mmz4281/2425/N1.csv",
    "Primeira Liga":   "https://www.football-data.co.uk/mmz4281/2425/P1.csv",
}


async def get_fdco_results(league: str) -> list[dict]:
    """
    Download historical results CSV from football-data.co.uk.
    Returns list of match dicts with FTHG, FTAG, FTR, B365H, B365D, B365A columns.
    No API key required.
    """
    url = FDCO_LEAGUE_URLS.get(league)
    if not url:
        logger.debug(f"football-data.co.uk: no URL for league '{league}'")
        return []
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.get(url)
            resp.raise_for_status()
        reader = csv.DictReader(io.StringIO(resp.text))
        rows = [row for row in reader if row.get("HomeTeam") and row.get("AwayTeam")]
        logger.debug(f"football-data.co.uk: {len(rows)} rows for {league}")
        return rows
    except Exception as e:
        logger.error(f"football-data.co.uk failed for {league}: {e}")
        return []


def fdco_to_corner_stats(rows: list[dict], team: str, is_home: bool) -> dict:
    """
    Compute corner averages from football-data.co.uk CSV rows.
    Columns used: HC (home corners), AC (away corners).
    """
    side = "H" if is_home else "A"
    opp  = "A" if is_home else "H"
    team_rows = [
        r for r in rows
        if (is_home and r.get("HomeTeam") == team) or
           (not is_home and r.get("AwayTeam") == team)
    ]
    if not team_rows:
        return {}

    c_for     = [float(r[f"{side}C"]) for r in team_rows if r.get(f"{side}C")]
    c_against = [float(r[f"{opp}C"])  for r in team_rows if r.get(f"{opp}C")]
    shots_for = [float(r[f"{side}S"]) for r in team_rows if r.get(f"{side}S")]
    poss_for  = [float(r[f"{side}Poss"]) for r in team_rows if r.get(f"{side}Poss")]

    avg = lambda lst: round(sum(lst) / len(lst), 2) if lst else None

    return {
        "avg_corners_for":     avg(c_for),
        "avg_corners_against": avg(c_against),
        "avg_shots_for":       avg(shots_for),
        "avg_possession":      avg(poss_for),
        "sample_size":         len(team_rows),
    }


# ── Option B: OpenLigaDB (free REST, no key, German focus) ───────────────────

OPENLIGA_BASE = "https://api.openligadb.de"


async def get_openliga_table(league: str = "bl1", season: int = 2024) -> list[dict]:
    """
    Fetch league table from OpenLigaDB. Free, no key.
    leagues: bl1=Bundesliga, bl2=2.Bundesliga, bl3=3.Liga
    """
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.get(f"{OPENLIGA_BASE}/getbltable/{league}/{season}")
            resp.raise_for_status()
            return resp.json()
    except Exception as e:
        logger.error(f"OpenLigaDB table failed: {e}")
        return []


# ── Option C: api.football-data.org (free tier WITH key) ─────────────────────

FOOTBALL_DATA_BASE = "https://api.football-data.org/v4"

# Competition IDs for api.football-data.org
COMPETITION_IDS = {
    "Premier League":    "PL",
    "La Liga":           "PD",
    "Bundesliga":        "BL1",
    "Serie A":           "SA",
    "Ligue 1":           "FL1",
    "Champions League":  "CL",
    "Europa League":     "EL",
    "Eredivisie":        "DED",
    "Primeira Liga":     "PPL",
}


async def get_football_data_standings(league: str) -> list[dict]:
    """
    Fetch standings from api.football-data.org.
    Requires free registration at football-data.org — takes 30 seconds.
    Add key to .env as FOOTBALL_DATA_API_KEY.
    If no key: returns empty list (graceful fallback).
    """
    key = getattr(settings, "football_data_api_key", "")
    if not key:
        return []  # Silently skip — key is optional

    comp = COMPETITION_IDS.get(league)
    if not comp:
        return []

    try:
        async with httpx.AsyncClient(
            timeout=10.0,
            headers={"X-Auth-Token": key},
        ) as client:
            resp = await client.get(f"{FOOTBALL_DATA_BASE}/competitions/{comp}/standings")
            resp.raise_for_status()
            data = resp.json()
            standings = data.get("standings", [{}])[0].get("table", [])
            return standings
    except httpx.HTTPStatusError as e:
        if e.response.status_code == 403:
            logger.warning("football-data.org: free tier doesn't cover this competition")
        else:
            logger.error(f"football-data.org standings failed: {e}")
        return []
    except Exception as e:
        logger.error(f"football-data.org error: {e}")
        return []


async def get_football_data_fixtures(league: str, matchday: int | None = None) -> list[dict]:
    """Fetch upcoming fixtures from api.football-data.org."""
    key = getattr(settings, "football_data_api_key", "")
    if not key:
        return []

    comp = COMPETITION_IDS.get(league)
    if not comp:
        return []

    params = {"status": "SCHEDULED"}
    if matchday:
        params["matchday"] = matchday

    try:
        async with httpx.AsyncClient(
            timeout=10.0,
            headers={"X-Auth-Token": key},
        ) as client:
            resp = await client.get(
                f"{FOOTBALL_DATA_BASE}/competitions/{comp}/matches",
                params=params,
            )
            resp.raise_for_status()
            return resp.json().get("matches", [])
    except Exception as e:
        logger.error(f"football-data.org fixtures failed: {e}")
        return []