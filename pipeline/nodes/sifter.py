from __future__ import annotations
from datetime import datetime, timezone, timedelta
from loguru import logger
from pipeline.state import PipelineState
from core.enums import CompetitionType
from core.resource_monitor import monitor
from config.settings import settings
import yaml
from pathlib import Path

_leagues_cfg: dict = {}


def _load_leagues() -> dict:
    global _leagues_cfg
    if not _leagues_cfg:
        p = Path("config/leagues.yaml")
        if p.exists():
            with open(p) as f:
                _leagues_cfg = yaml.safe_load(f)
    return _leagues_cfg


async def sifter(state: PipelineState) -> PipelineState:
    """
    Gate 1 — The Sifter.

    Filters oracle-passed matches by:
    - Odds in range [min_odds, max_odds]  (default 1.15–1.70)
    - League on whitelist
    - Kick-off within window (default 48h)
    - Not a volatile competition (cups, friendlies)
    """
    monitor.check()
    state.setdefault("sifter_passed", [])
    cfg = _load_leagues()

    whitelisted = set(cfg.get("whitelisted_leagues", []))
    volatile = set(cfg.get("volatile_leagues", []))

    cutoff = datetime.now(tz=timezone.utc) + timedelta(hours=settings.kickoff_window_hours)
    now = datetime.now(tz=timezone.utc)

    passed = []
    for match in state.get("oracle_passed", []):
        # Kick-off window
        ko = match.kick_off
        if ko.tzinfo is None:
            ko = ko.replace(tzinfo=timezone.utc)

        if ko <= now:
            state["errors"].append(f"Sifter: '{match.display_name}' kick-off in the past")
            continue
        if ko > cutoff:
            state["errors"].append(f"Sifter: '{match.display_name}' too far ahead")
            continue

        # Volatile competition
        if match.league in volatile:
            match.competition_type = CompetitionType.DOMESTIC_CUP
            state["errors"].append(f"Sifter: '{match.display_name}' volatile league ({match.league})")
            continue

        # League whitelist (warn but don't kill if no whitelist configured)
        if whitelisted and match.league not in whitelisted:
            state["errors"].append(f"Sifter: '{match.display_name}' not in whitelisted leagues")
            continue

        # Odds range — check the edge outcome
        outcome = max(match.pinnacle_edge, key=match.pinnacle_edge.get) if match.pinnacle_edge else "home"
        if match.best_odds:
            odds_val = getattr(match.best_odds, f"{outcome}_win", None) or match.best_odds.home_win
            if not (settings.min_odds <= odds_val <= settings.max_odds):
                state["errors"].append(
                    f"Sifter: '{match.display_name}' odds {odds_val:.2f} out of range "
                    f"[{settings.min_odds}–{settings.max_odds}]"
                )
                continue

        passed.append(match)

    state["sifter_passed"] = passed
    logger.info(f"Sifter: {len(passed)} matches passed")
    return state
