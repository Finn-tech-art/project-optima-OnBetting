from __future__ import annotations
"""
Betika scraper — no API key required.
Uses Playwright to intercept the XHR data that Betika's own website loads.

HOW TO FIND THE ENDPOINT IF IT BREAKS:
1. Open betika.com in Chrome
2. F12 → Network tab → Filter: XHR
3. Reload the page
4. Look for requests returning JSON with match odds
5. Copy the URL pattern and update XHR_PATTERNS below
"""
import asyncio
import json
import random
from datetime import datetime, timezone
from typing import Optional
from loguru import logger
from scraper.browser import browser_manager
from core.resource_monitor import monitor

BETIKA_BASE = "https://www.betika.com/en-ke"

# Patterns to match Betika's internal API calls — update if Betika changes their URLs
XHR_PATTERNS = [
    "api/v1/highlights",
    "api/sports/highlights",
    "api/v1/sports",
    "/highlights",
    "prematch",
    # Betika live API seen in the site XHRs
    "uo/matches",
    "api.betika.com/v1/uo/matches",
]

MIN_DELAY_MS = 800
MAX_DELAY_MS = 2500


async def scrape_betika_highlights() -> list[dict]:
    """
    Navigate to Betika and intercept the JSON data it loads for match listings.
    No API key. No login. Uses the same requests the website makes.
    """
    monitor.check()
    logger.info("Scraping Betika via XHR intercept...")

    captured_data: list[dict] = []

    async def on_response(response):
        url = response.url
        if not any(p in url for p in XHR_PATTERNS):
            return
        try:
            ct = response.headers.get("content-type", "")
            if "json" not in ct:
                return
            data = await response.json()
            captured_data.append({"url": url, "data": data})
            logger.debug(f"Captured XHR: {url[:80]}")
        except Exception:
            pass

    ctx = await browser_manager.new_context()
    try:
        page = await ctx.new_page()
        await page.route("**/*", lambda route: (
            asyncio.ensure_future(route.abort())
            if route.request.resource_type in {"image", "stylesheet", "font", "media"}
            else asyncio.ensure_future(route.continue_())
        ))
        page.on("response", on_response)
        await page.goto(BETIKA_BASE, wait_until="domcontentloaded", timeout=30_000)
        await page.wait_for_timeout(random.randint(MIN_DELAY_MS, MAX_DELAY_MS))
        await page.evaluate("window.scrollTo(0, 500)")
        await page.wait_for_timeout(800)
    except Exception as e:
        logger.error(f"Betika page load failed: {e}")
    finally:
        await ctx.close()

    raw_matches = _extract_best_matches(captured_data)
    logger.info(f"Betika: {len(raw_matches)} raw matches captured")
    return raw_matches


def _extract_best_matches(captured: list[dict]) -> list[dict]:
    best: list[dict] = []
    for item in captured:
        candidates = _find_match_list(item["data"])
        if len(candidates) > len(best):
            best = candidates
    return best


def _find_match_list(data) -> list[dict]:
    if isinstance(data, list):
        if data and isinstance(data[0], dict) and _looks_like_match(data[0]):
            return data
        for item in data:
            result = _find_match_list(item)
            if result:
                return result
    elif isinstance(data, dict):
        for key in ["data", "matches", "results", "events", "fixtures", "games"]:
            if key in data:
                result = _find_match_list(data[key])
                if result:
                    return result
        for v in data.values():
            result = _find_match_list(v)
            if result:
                return result
    return []


def _looks_like_match(obj: dict) -> bool:
    text = json.dumps(obj).lower()
    has_teams = any(k in obj for k in ["home", "away", "team_a", "team_b", "home_team", "away_team"])
    has_odds  = any(k in text for k in ["odds", "1x2", "win", "price", "coefficient"])
    return has_teams and has_odds


def _extract_odds(raw: dict) -> tuple[float, Optional[float], float]:
    home_odds, draw_odds, away_odds = 0.0, None, 0.0

    # Prefer explicit top-level fields if present
    if raw.get("home_odd") or raw.get("neutral_odd") or raw.get("away_odd"):
        try:
            home_odds = float(raw.get("home_odd") or 0)
        except Exception:
            home_odds = 0.0
        try:
            draw_val = raw.get("neutral_odd") or raw.get("draw_odd") or raw.get("draw")
            draw_odds = float(draw_val) if draw_val else None
        except Exception:
            draw_odds = None
        try:
            away_odds = float(raw.get("away_odd") or 0)
        except Exception:
            away_odds = 0.0

        return home_odds, draw_odds, away_odds

    # raw['odds'] is often a list of market dicts; handle the Betika shape
    if "odds" in raw and isinstance(raw["odds"], list):
        for market in raw["odds"]:
            mname = str(market.get("name") or market.get("type") or "").lower()
            # look for 1X2 / Match Result markets
            if "1x2" in mname or "match" in mname or "winner" in mname or mname.strip() == "":
                selections = market.get("odds") or market.get("selections") or market.get("outcomes") or []
                if isinstance(selections, list):
                    for sel in selections:
                        display = str(sel.get("display") or sel.get("name") or "").strip()
                        # odd value fields vary: 'odd_value', 'odd', 'odd_value'
                        val = sel.get("odd_value") or sel.get("odd") or sel.get("oddValue") or sel.get("value") or sel.get("odd_value")
                        try:
                            p = float(val) if val not in (None, "") else 0.0
                        except Exception:
                            p = 0.0
                        if display == "1" or display.lower() in (raw.get("home_team", "").lower(), "home"):
                            home_odds = p
                        elif display.upper() == "X" or display.lower() == "draw":
                            draw_odds = p
                        elif display == "2" or display.lower() in (raw.get("away_team", "").lower(), "away"):
                            away_odds = p
                    # once parsed, stop searching markets
                    if home_odds and away_odds:
                        break

    # Fallback to markets key
    if "markets" in raw and isinstance(raw["markets"], list):
        for market in raw["markets"]:
            mname = str(market.get("name") or market.get("type") or "").lower()
            if "1x2" not in mname and "match" not in mname:
                continue
            for sel in market.get("selections") or market.get("outcomes") or []:
                name = str(sel.get("name") or sel.get("type") or "")
                try:
                    val = float(sel.get("odds") or sel.get("price") or sel.get("value") or 0)
                except Exception:
                    val = 0.0
                if "home" in name.lower() or name == "1":
                    home_odds = val
                elif "draw" in name.lower() or name == "x":
                    draw_odds = val
                elif "away" in name.lower() or name == "2":
                    away_odds = val

    return home_odds, draw_odds, away_odds


def parse_betika_match(raw: dict) -> Optional[dict]:
    try:
        home = (raw.get("home_team") or raw.get("home") or raw.get("team_a") or raw.get("teamA") or "").strip()
        away = (raw.get("away_team") or raw.get("away") or raw.get("team_b") or raw.get("teamB") or "").strip()
        league = (raw.get("league_name") or raw.get("league") or raw.get("competition") or "Unknown").strip()
        match_id = str(raw.get("id") or raw.get("match_id") or raw.get("fixture_id") or raw.get("game_id") or "")

        ko_raw = raw.get("start_time") or raw.get("kick_off") or raw.get("date") or raw.get("startTime") or ""
        if isinstance(ko_raw, (int, float)):
            ts = float(ko_raw)
            if ts > 1e12:  # ms -> s
                ts = ts / 1000.0
            kick_off = datetime.fromtimestamp(ts, tz=timezone.utc)
        elif isinstance(ko_raw, str) and ko_raw:
            try:
                kick_off = datetime.fromisoformat(ko_raw.replace("Z", "+00:00"))
            except Exception:
                try:
                    kick_off = datetime.strptime(ko_raw, "%Y-%m-%d %H:%M:%S")
                except Exception:
                    return None
            if kick_off.tzinfo is None:
                kick_off = kick_off.replace(tzinfo=timezone.utc)
        else:
            return None

        home_odds, draw_odds, away_odds = _extract_odds(raw)

        if not home or not away or home_odds <= 1.0:
            return None

        return {
            "match_id": match_id,
            "home_team": home,
            "away_team": away,
            "league": league,
            "kick_off": kick_off.isoformat(),
            "odds": {"home_win": home_odds, "draw": draw_odds, "away_win": away_odds},
            "bookmaker": "betika",
        }
    except Exception as e:
        logger.debug(f"parse_betika_match: {e}")
        return None


async def get_betika_matches() -> list[dict]:
    raw_list = await scrape_betika_highlights()
    parsed = [parse_betika_match(r) for r in raw_list]
    valid = [m for m in parsed if m is not None]
    logger.info(f"Betika: {len(valid)}/{len(raw_list)} matches parsed")
    return valid