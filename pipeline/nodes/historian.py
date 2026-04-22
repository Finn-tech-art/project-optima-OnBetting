from __future__ import annotations
from loguru import logger
from pipeline.state import PipelineState
from core.resource_monitor import monitor
from memory.retrieve import get_similar_matches, compute_historical_stats
from config.settings import settings

MIN_HISTORICAL_N_FOR_KILL = 20
HISTORICAL_KILL_WIN_RATE = 0.58   # If we've been wrong >42% in similar cases → kill


async def historian(state: PipelineState) -> PipelineState:
    """
    Gate 5 — The Historian.
    Queries Qdrant for similar historical matches.
    Attaches historical_win_rate and historical_n to each prediction.
    Kills matches where the model has a proven systematic failure pattern.
    """
    monitor.check()
    state.setdefault("historian_passed", [])

    passed = []
    for match in state.get("syllogized", []):
        if not match.context or not match.context.context_summary:
            match.historical_n = 0
            match.historical_win_rate = 0.5
            passed.append(match)
            continue

        try:
            similar = await get_similar_matches(
                match.context.context_summary, limit=15
            )
            stats = compute_historical_stats(similar)

            match.historical_n = stats["n"]
            match.historical_win_rate = stats["win_rate"]

            # Systematic failure check
            if (
                stats["n"] >= MIN_HISTORICAL_N_FOR_KILL
                and stats["win_rate"] < HISTORICAL_KILL_WIN_RATE
            ):
                state["errors"].append(
                    f"Historian KILL '{match.display_name}': "
                    f"only {stats['win_rate']:.0%} win rate "
                    f"in {stats['n']} similar historical cases"
                )
                continue

            passed.append(match)

        except Exception as e:
            logger.error(f"Historian failed for '{match.display_name}': {e}")
            # Don't kill — missing history is not a reason to skip
            match.historical_n = 0
            match.historical_win_rate = 0.5
            passed.append(match)

    state["historian_passed"] = passed
    logger.info(f"Historian: {len(passed)} matches passed")
    return state
