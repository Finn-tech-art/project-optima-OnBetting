from __future__ import annotations
import sqlite3
import json
from datetime import datetime, timedelta
from pathlib import Path
from loguru import logger
from config.settings import settings


class IntelligenceDB:
    """
    SQLite wrapper for structured intelligence lookups:
    referee stats, keeper PSxG, manager rotation patterns, corner rates.
    Uses WAL mode for safe concurrent reads.
    """

    def __init__(self) -> None:
        db_path = Path(settings.sqlite_path)
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(db_path), check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        schema_path = Path("config/schema.sql")
        if schema_path.exists():
            with open(schema_path) as f:
                self.conn.executescript(f.read())
            self.conn.commit()

    # ── Referee ───────────────────────────────────────────────────────────────

    def get_referee_profile(self, name: str, last_n: int = 50) -> dict | None:
        if not name:
            return None
        row = self.conn.execute("""
            SELECT referee_name,
                   COUNT(*) AS games,
                   ROUND(AVG(home_win), 3) AS home_win_rate,
                   ROUND(AVG(total_yellows), 2) AS avg_yellows,
                   ROUND(AVG(total_reds), 3) AS avg_reds,
                   ROUND(AVG(total_penalties), 3) AS avg_penalties
            FROM (
                SELECT * FROM referee_stats
                WHERE referee_name = ?
                ORDER BY match_date DESC
                LIMIT ?
            )
        """, [name, last_n]).fetchone()
        return dict(row) if row and row["games"] > 0 else None

    def insert_referee_stat(self, data: dict) -> None:
        self.conn.execute("""
            INSERT OR IGNORE INTO referee_stats
            (referee_name, match_id, match_date, league, home_team, away_team,
             home_goals, away_goals, home_win, total_yellows, total_reds, total_penalties)
            VALUES (:referee_name, :match_id, :match_date, :league, :home_team, :away_team,
                    :home_goals, :away_goals, :home_win, :total_yellows, :total_reds, :total_penalties)
        """, data)
        self.conn.commit()

    # ── Goalkeeper ────────────────────────────────────────────────────────────

    def get_keeper_psxg(self, team: str, last_n: int = 10) -> float | None:
        row = self.conn.execute("""
            SELECT ROUND(AVG(psxg_pm), 3) AS avg_psxg_pm
            FROM (
                SELECT psxg_pm FROM keeper_stats
                WHERE team = ?
                ORDER BY match_date DESC
                LIMIT ?
            )
        """, [team, last_n]).fetchone()
        val = row["avg_psxg_pm"] if row else None
        return float(val) if val is not None else None

    def insert_keeper_stat(self, data: dict) -> None:
        self.conn.execute("""
            INSERT OR IGNORE INTO keeper_stats
            (keeper_name, team, match_id, match_date, league, psxg_faced, goals_conceded, saves, psxg_pm)
            VALUES (:keeper_name, :team, :match_id, :match_date, :league,
                    :psxg_faced, :goals_conceded, :saves, :psxg_pm)
        """, data)
        self.conn.commit()

    # ── Manager Rotation ──────────────────────────────────────────────────────

    def get_manager_rotation_avg(self, team: str, last_n: int = 20) -> float:
        row = self.conn.execute("""
            SELECT ROUND(AVG(players_rotated), 2) AS avg_rot
            FROM (
                SELECT players_rotated FROM manager_patterns
                WHERE team = ?
                ORDER BY match_date DESC
                LIMIT ?
            )
        """, [team, last_n]).fetchone()
        val = row["avg_rot"] if row else None
        return float(val) if val is not None else 2.0

    def insert_manager_pattern(self, data: dict) -> None:
        self.conn.execute("""
            INSERT OR IGNORE INTO manager_patterns
            (manager_name, team, match_id, match_date, competition, days_since_last, players_rotated, formation, won)
            VALUES (:manager_name, :team, :match_id, :match_date, :competition,
                    :days_since_last, :players_rotated, :formation, :won)
        """, data)
        self.conn.commit()

    # ── Corner Stats ──────────────────────────────────────────────────────────

    def get_corner_stats(self, team: str, is_home: bool, last_n: int = 7) -> dict | None:
        row = self.conn.execute("""
            SELECT ROUND(AVG(corners_for), 2) AS avg_corners_for,
                   ROUND(AVG(corners_against), 2) AS avg_corners_against,
                   ROUND(AVG(possession), 1) AS avg_possession,
                   ROUND(AVG(deep_completions), 1) AS avg_deep_completions,
                   ROUND(AVG(shots_for), 1) AS avg_shots_for,
                   ROUND(AVG(xg_for), 3) AS avg_xg_for,
                   ROUND(AVG(ppda), 2) AS avg_ppda
            FROM (
                SELECT * FROM corner_stats
                WHERE team = ? AND is_home = ?
                ORDER BY match_date DESC
                LIMIT ?
            )
        """, [team, 1 if is_home else 0, last_n]).fetchone()
        return dict(row) if row else None

    def insert_corner_stat(self, data: dict) -> None:
        self.conn.execute("""
            INSERT OR IGNORE INTO corner_stats
            (team, match_id, match_date, league, is_home, corners_for, corners_against,
             possession, deep_completions, shots_for, xg_for, ppda)
            VALUES (:team, :match_id, :match_date, :league, :is_home, :corners_for,
                    :corners_against, :possession, :deep_completions, :shots_for, :xg_for, :ppda)
        """, data)
        self.conn.commit()

    # ── Analysis Cache ────────────────────────────────────────────────────────

    def cache_analysis(self, match_id: str, data: dict, ttl_hours: int = 12) -> None:
        expires = (datetime.utcnow() + timedelta(hours=ttl_hours)).isoformat()
        self.conn.execute("""
            INSERT OR REPLACE INTO analysis_cache (match_id, analysis_json, expires_at)
            VALUES (?, ?, ?)
        """, [match_id, json.dumps(data), expires])
        self.conn.commit()

    def get_cached_analysis(self, match_id: str) -> dict | None:
        row = self.conn.execute("""
            SELECT analysis_json FROM analysis_cache
            WHERE match_id = ? AND expires_at > ?
        """, [match_id, datetime.utcnow().isoformat()]).fetchone()
        return json.loads(row["analysis_json"]) if row else None

    # ── Outcomes ──────────────────────────────────────────────────────────────

    def insert_outcome(self, data: dict) -> None:
        self.conn.execute("""
            INSERT OR REPLACE INTO outcomes
            (prediction_id, match_id, market, predicted_prob, actual_result, was_correct, brier, resolved_at)
            VALUES (:prediction_id, :match_id, :market, :predicted_prob,
                    :actual_result, :was_correct, :brier, :resolved_at)
        """, data)
        self.conn.commit()

    def get_recent_brier(self, last_n: int = 50) -> float | None:
        row = self.conn.execute("""
            SELECT ROUND(AVG(brier), 4) AS avg_brier
            FROM (
                SELECT brier FROM outcomes
                WHERE brier IS NOT NULL
                ORDER BY resolved_at DESC
                LIMIT ?
            )
        """, [last_n]).fetchone()
        return float(row["avg_brier"]) if row and row["avg_brier"] is not None else None

    def close(self) -> None:
        self.conn.close()
