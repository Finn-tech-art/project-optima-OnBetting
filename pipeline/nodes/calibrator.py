from __future__ import annotations
from loguru import logger
from pipeline.state import PipelineState
from core.enums import ConfidenceTier
from core.resource_monitor import monitor
from config.settings import settings


def _calibrate(match) -> dict[str, float]:
    """
    4-source weighted blend:
      Pinnacle (sharp market)  — highest weight
      Syllogism (LLM context)  — medium weight
      ELO model (base stat)    — medium weight
      Historical outcomes      — grows with sample size, capped at 25%
    """
    n = match.historical_n
    w_hist = min(settings.historical_weight_cap, n / 100 * settings.historical_weight_cap)
    remaining = 1.0 - w_hist
    w_pin = remaining * (settings.pinnacle_base_weight / (settings.pinnacle_base_weight + settings.syllogism_base_weight + settings.model_base_weight))
    w_syl = remaining * (settings.syllogism_base_weight / (settings.pinnacle_base_weight + settings.syllogism_base_weight + settings.model_base_weight))
    w_mod = remaining * (settings.model_base_weight / (settings.pinnacle_base_weight + settings.syllogism_base_weight + settings.model_base_weight))

    blended = {}
    for outcome in ["home", "draw", "away"]:
        pin_p = match.pinnacle_prob.get(outcome, 0.0)
        syl_p = match.adjusted_prob.get(outcome, 0.0)
        mod_p = match.model_prob.get(outcome, 0.0)
        hist_p = match.historical_win_rate if outcome == match.recommended_outcome else (1 - match.historical_win_rate) / 2

        blended[outcome] = (
            w_pin  * pin_p +
            w_syl  * syl_p +
            w_mod  * mod_p +
            w_hist * hist_p
        )

    # Normalise to sum 1.0
    total = sum(blended.values())
    if total > 0:
        blended = {k: round(v / total, 4) for k, v in blended.items()}
    return blended


def _compute_ev(match) -> dict[str, float]:
    """EV vs Betika's actual odds (what we bet at)."""
    ev = {}
    if not match.best_odds:
        return ev
    for outcome in ["home", "draw", "away"]:
        odds_val = getattr(match.best_odds, f"{outcome}_win" if outcome != "draw" else "draw", None)
        if odds_val and odds_val > 1.0:
            prob = match.calibrated_prob.get(outcome, 0.0)
            ev[outcome] = round(prob * odds_val - 1.0, 4)
    return ev


def _classify_tier(prob: float) -> ConfidenceTier:
    if prob >= 0.88:
        return ConfidenceTier.ULTRA_BANKER
    if prob >= 0.78:
        return ConfidenceTier.STRONG_BANKER
    if prob >= 0.70:
        return ConfidenceTier.SOFT_BANKER
    return ConfidenceTier.STANDARD


async def calibrator(state: PipelineState) -> PipelineState:
    """
    Gate 6 — The Calibrator.
    Produces the final calibrated probability and EV.
    Filters out matches below min_calibrated_prob.
    """
    monitor.check()
    state.setdefault("calibrated", [])

    passed = []
    for match in state.get("historian_passed", []):
        try:
            match.calibrated_prob = _calibrate(match)
            match.ev = _compute_ev(match)

            best_prob = match.calibrated_prob.get(match.recommended_outcome, 0.0)
            match.confidence_tier = _classify_tier(best_prob)

            if best_prob < settings.min_calibrated_prob:
                state["errors"].append(
                    f"Calibrator: '{match.display_name}' calibrated prob "
                    f"{best_prob:.1%} < min {settings.min_calibrated_prob:.1%}"
                )
                continue

            # Check positive EV on the recommended outcome
            ev_val = match.ev.get(match.recommended_outcome, -1.0)
            if ev_val < settings.min_ev_threshold:
                state["errors"].append(
                    f"Calibrator: '{match.display_name}' EV {ev_val:.1%} below threshold"
                )
                continue

            passed.append(match)

        except Exception as e:
            logger.error(f"Calibrator error for '{match.display_name}': {e}")
            state["errors"].append(str(e))

    state["calibrated"] = passed
    logger.info(f"Calibrator: {len(passed)} matches passed")
    return state
