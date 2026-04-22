#!/usr/bin/env python
"""
seed_memory.py — Pre-populate Qdrant and SQLite with synthetic historical data.

Run once after setup:
    uv run python scripts/seed_memory.py

This gives the Historian gate some data to work with from day one,
and seeds referee/keeper/corner stats into SQLite.
"""
from __future__ import annotations
import sys
import asyncio
import json
import random
import uuid
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from loguru import logger
from config.settings import settings
from memory.client import get_client
from memory.embedder import embed
from memory.store import store_prediction, store_outcome
from intelligence.db import IntelligenceDB
from core.models import Match, BestOdds, RawOdds, ContextSignals, SyllogismResult, MarketDecision
from core.enums import MarketType
from qdrant_client.models import PointStruct

settings.ensure_data_dirs()
logger.remove()
logger.add(sys.stdout, level="INFO", colorize=True,
           format="<green>{time:HH:mm:ss}</green> | {message}")

TEAMS = [
    ("Arsenal", "Chelsea", "Premier League"),
    ("Real Madrid", "Barcelona", "La Liga"),
    ("Bayern Munich", "Borussia Dortmund", "Bundesliga"),
    ("Juventus", "AC Milan", "Serie A"),
    ("PSG", "Marseille", "Ligue 1"),
    ("Manchester City", "Liverpool", "Premier League"),
    ("Atletico Madrid", "Valencia", "La Liga"),
    ("Inter Milan", "Napoli", "Serie A"),
    ("Ajax", "PSV", "Eredivisie"),
    ("Benfica", "Porto", "Primeira Liga"),
]

REFEREES = ["M. Oliver", "A. Taylor", "C. Kavanagh", "D. Coote", "S. Attwell"]
KEEPERS = [
    ("Arsenal", "D. Raya"),
    ("Chelsea", "R. Sanchez"),
    ("Real Madrid", "A. Lunin"),
    ("Barcelona", "I. Pena"),
    ("Bayern Munich", "M. Neuer"),
    ("Manchester City", "E. Haaland"),
    ("Liverpool", "A. Becker"),
    ("PSG", "G. Donnarumma"),
    ("Juventus", "W. Szczesny"),
    ("Inter Milan", "Y. Sommer"),
]


def _random_date(days_back_max: int = 180) -> datetime:
    delta = random.randint(1, days_back_max)
    return datetime.utcnow() - timedelta(days=delta)


def _make_synthetic_match(home: str, away: str, league: str,
                           date: datetime) -> Match:
    home_odds = round(random.uniform(1.15, 1.45), 2)
    return Match(
        id=f"{home[:3]}_{away[:3]}_{date.strftime('%Y%m%d')}_{uuid.uuid4().hex[:4]}",
        home_team=home, away_team=away, league=league,
        kick_off=date,
        best_odds=BestOdds(home_win=home_odds, draw=6.0, away_win=12.0),
        odds=[RawOdds(bookmaker="betika", home_win=home_odds, draw=6.0, away_win=12.0)],
        implied_prob={"home": 1/home_odds, "draw": 1/6.0, "away": 1/12.0},
        pinnacle_prob={"home": round(1/home_odds + 0.05, 3), "draw": 0.08, "away": 0.04},
        pinnacle_edge={"home": 0.05},
        confirmed_edge=0.05,
        model_prob={"home": 0.80, "draw": 0.12, "away": 0.08},
        adjusted_prob={"home": 0.83, "draw": 0.10, "away": 0.07},
        calibrated_prob={"home": 0.84, "draw": 0.10, "away": 0.06},
        historical_n=0,
        historical_win_rate=0.5,
        risk_score=0.15,
        bus_score=round(random.uniform(0.2, 0.7), 2),
        context=ContextSignals(
            home_xg_for=round(random.uniform(1.0, 2.5), 2),
            home_xg_against=round(random.uniform(0.8, 1.8), 2),
            away_xg_for=round(random.uniform(0.8, 1.8), 2),
            away_xg_against=round(random.uniform(1.0, 2.2), 2),
            home_elo=round(random.uniform(1600, 1900), 0),
            away_elo=round(random.uniform(1400, 1700), 0),
            elo_diff=round(random.uniform(50, 300), 0),
            home_rest_days=random.randint(3, 8),
            away_rest_days=random.randint(3, 8),
            home_games_last_14d=random.randint(1, 3),
            context_summary=(
                f"{home} vs {away} in {league}. "
                f"ELO gap around +150. xG differential positive for home team. "
                f"Away team missing key midfielder. Home team in good form."
            ),
        ),
        syllogism=SyllogismResult(
            recommended_outcome="home",
            confidence_in_conclusion=round(random.uniform(0.72, 0.90), 2),
            adjusted_prob_home=0.84, adjusted_prob_draw=0.10, adjusted_prob_away=0.06,
        ),
        market_decision=MarketDecision(
            market=MarketType.DNB,
            specific_market="Draw No Bet",
            confidence=0.84,
        ),
    )


async def seed_qdrant(n: int = 80) -> None:
    logger.info(f"Seeding Qdrant with {n} synthetic predictions...")
    client = get_client()

    for i in range(n):
        home, away, league = random.choice(TEAMS)
        date = _random_date(180)
        match = _make_synthetic_match(home, away, league, date)

        pred_id = store_prediction(match)

        # 85% of historical predictions were correct (realistic for high-confidence selection)
        was_correct = random.random() < 0.82
        actual = "home" if was_correct else random.choice(["draw", "away"])
        predicted_prob = match.calibrated_prob.get("home", 0.84)

        store_outcome(pred_id, match.id, actual, predicted_prob, "dnb")

        if i % 20 == 0:
            logger.info(f"  {i}/{n} predictions seeded...")

    logger.info(f"Qdrant seeded — {n} predictions + outcomes stored")


def seed_sqlite() -> None:
    logger.info("Seeding SQLite with referee, keeper, corner stats...")
    db = IntelligenceDB()

    # Referee stats
    for ref in REFEREES:
        for i in range(40):
            home_t, away_t, league = random.choice(TEAMS)
            home_win = 1 if random.random() < 0.48 else 0
            db.insert_referee_stat({
                "referee_name": ref,
                "match_id": f"ref_{uuid.uuid4().hex[:8]}",
                "match_date": _random_date(300).strftime("%Y-%m-%d"),
                "league": league,
                "home_team": home_t,
                "away_team": away_t,
                "home_goals": random.randint(0, 4),
                "away_goals": random.randint(0, 3),
                "home_win": home_win,
                "total_yellows": random.randint(2, 7),
                "total_reds": random.randint(0, 1),
                "total_penalties": random.randint(0, 1),
            })

    # Keeper stats
    for team, keeper in KEEPERS:
        for i in range(15):
            psxg = round(random.uniform(0.8, 2.2), 2)
            gc = random.randint(0, 3)
            db.insert_keeper_stat({
                "keeper_name": keeper,
                "team": team,
                "match_id": f"gk_{uuid.uuid4().hex[:8]}",
                "match_date": _random_date(120).strftime("%Y-%m-%d"),
                "league": "Premier League",
                "psxg_faced": psxg,
                "goals_conceded": gc,
                "saves": random.randint(2, 8),
                "psxg_pm": round(psxg - gc, 3),
            })

    # Corner stats
    for home_t, away_t, league in TEAMS:
        for team, is_home in [(home_t, True), (away_t, False)]:
            for i in range(10):
                db.insert_corner_stat({
                    "team": team,
                    "match_id": f"corn_{uuid.uuid4().hex[:8]}",
                    "match_date": _random_date(150).strftime("%Y-%m-%d"),
                    "league": league,
                    "is_home": 1 if is_home else 0,
                    "corners_for": random.randint(3, 9),
                    "corners_against": random.randint(2, 7),
                    "possession": round(random.uniform(40, 70), 1),
                    "deep_completions": random.randint(2, 12),
                    "shots_for": random.randint(8, 20),
                    "xg_for": round(random.uniform(0.8, 2.5), 2),
                    "ppda": round(random.uniform(6, 25), 1),
                })

    logger.info("SQLite seeded — referee, keeper, corner stats populated")


def main() -> None:
    asyncio.run(seed_qdrant(80))
    seed_sqlite()
    logger.info("Seed complete. Run `uv run python scripts/run_pipeline.py --sample` to test.")


if __name__ == "__main__":
    main()
