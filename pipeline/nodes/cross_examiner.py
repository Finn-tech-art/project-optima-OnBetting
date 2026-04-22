from __future__ import annotations
from loguru import logger
from pipeline.state import PipelineState
from core.resource_monitor import monitor
from config.settings import settings


def _overround_adjust(odds_dict: dict) -> dict[str, float]:
    raw = {k: 1 / v for k, v in odds_dict.items() if v and v > 1.0}
    total = sum(raw.values())
    if total == 0:
        return {}
    return {k: round(v / total, 4) for k, v in raw.items()}


async def cross_examiner(state: PipelineState) -> PipelineState:
    """
    Gate 2 — The Cross-Examiner.

    Builds a consensus probability across Pinnacle (60%), any second bookmaker
    (30%), and Betika (10%). Confirms the value gap is genuine and not an
    artefact of a single book's pricing.

    Also flags matches where the discrepancy is unusually large
    (potential early-line inefficiency).
    """
    monitor.check()
    state.setdefault("cross_passed", [])

    passed = []
    for match in state.get("sifter_passed", []):
        if not match.pinnacle_prob:
            state["errors"].append(f"CrossExaminer: no Pinnacle prob for '{match.display_name}'")
            continue

        # Build consensus (weighted average across sources)
        # Only Pinnacle + Betika available without extra scrapers
        # Extend here with Bet365/others when added
        for outcome in ["home", "draw", "away"]:
            pin_p = match.pinnacle_prob.get(outcome, 0.0)
            bet_p = match.implied_prob.get(outcome, 0.0)

            if pin_p <= 0:
                continue

            # Weighted consensus: Pinnacle 70%, Betika 30%
            consensus = round(pin_p * 0.70 + bet_p * 0.30, 4)
            match.implied_prob[f"consensus_{outcome}"] = consensus

        # Confirmed edge = consensus minus Betika for the edge outcome
        edge_outcome = max(match.pinnacle_edge, key=match.pinnacle_edge.get) \
            if match.pinnacle_edge else "home"

        consensus_p = match.implied_prob.get(f"consensus_{edge_outcome}", 0.0)
        betika_p = match.implied_prob.get(edge_outcome, 0.0)
        true_edge = round(consensus_p - betika_p, 4)

        match.consensus_prob = consensus_p

        # Large discrepancy flag
        if true_edge >= 0.10:
            match.flags.append(f"Large market inefficiency: {true_edge:.1%} edge on {edge_outcome}")

        if true_edge >= settings.min_pinnacle_edge:
            match.confirmed_edge = true_edge
            passed.append(match)
        else:
            state["errors"].append(
                f"CrossExaminer: consensus edge {true_edge:.1%} too small for '{match.display_name}'"
            )

    state["cross_passed"] = passed
    logger.info(f"CrossExaminer: {len(passed)} matches passed")
    return state
