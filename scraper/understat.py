from __future__ import annotations
import httpx
import json
import re
from loguru import logger
from scraper.browser import browser_manager

UNDERSTAT_BASE = "https://understat.com"

LEAGUE_SLUGS = {
    "Premier League": "EPL",
    "La Liga": "La_liga",
    "Bundesliga": "Bundesliga",
    "Serie A": "Serie_A",
    "Ligue 1": "Ligue_1",
    "Russian Premier League": "RFPL",
}


async def get_team_stats(team_name: str, league: str, season: str = "2024") -> dict:
    """
    Scrape per-game xG, possession, PPDA stats for a team from understat.
    Returns a dict with averaged stats over the last N games.
    """
    league_slug = LEAGUE_SLUGS.get(league, "EPL")
    url = f"{UNDERSTAT_BASE}/team/{team_name}/{season}"

    try:
        html = await browser_manager.fetch_page_text(url, timeout=20_000)
        if not html:
            return {}

        # Understat embeds data as JS variables: var datesData = JSON.parse(...)
        match = re.search(r"var\s+datesData\s*=\s*JSON\.parse\('(.+?)'\)", html)
        if not match:
            logger.debug(f"understat: datesData not found for {team_name}")
            return {}

        # The JSON is escaped inside a JS string
        raw_json = match.group(1).encode("utf-8").decode("unicode_escape")
        games: list[dict] = json.loads(raw_json)

        if not games:
            return {}

        # Take last 7 games
        recent = games[-7:]

        xg_for_list, xg_against_list, ppda_list = [], [], []
        shots_list, deep_list, poss_list = [], [], []

        for g in recent:
            xg_for_list.append(float(g.get("xG", 0) or 0))
            xg_against_list.append(float(g.get("xGA", 0) or 0))
            shots_list.append(float(g.get("npxG", 0) or 0))

            # PPDA not always in datesData; use a default
            ppda_list.append(float(g.get("ppda", {}).get("att", 10) or 10))
            deep_list.append(float(g.get("deep", 0) or 0))

        avg = lambda lst: round(sum(lst) / len(lst), 3) if lst else 0.0

        return {
            "xg_for": avg(xg_for_list),
            "xg_against": avg(xg_against_list),
            "ppda": avg(ppda_list),
            "deep_completions": avg(deep_list),
            "shots_for": avg(shots_list),
            "games_scraped": len(recent),
        }

    except Exception as e:
        logger.error(f"understat get_team_stats failed for {team_name}: {e}")
        return {}
