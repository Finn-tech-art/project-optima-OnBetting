from __future__ import annotations
import uuid
from datetime import datetime
from loguru import logger
from qdrant_client.models import PointStruct
from memory.client import get_client
from memory.embedder import embed
from core.models import Match, MatchOutcome


def store_prediction(match: Match) -> str:
    """
    Store a finalised prediction in Qdrant 'match_predictions'.
    Returns the generated point ID.
    """
    if not match.context or not match.context.context_summary:
        logger.warning(f"store_prediction: no context summary for '{match.display_name}' — skipping")
        return ""

    point_id = str(uuid.uuid4())
    vector = embed(match.context.context_summary)

    outcome = match.recommended_outcome
    payload = {
        "prediction_id": point_id,
        "match_id": match.id,
        "home_team": match.home_team,
        "away_team": match.away_team,
        "league": match.league,
        "recommended_outcome": outcome,
        "market": match.market_decision.market.value if match.market_decision else "win",
        "calibrated_prob_home": match.calibrated_prob.get("home", 0.0),
        "calibrated_prob_draw": match.calibrated_prob.get("draw", 0.0),
        "calibrated_prob_away": match.calibrated_prob.get("away", 0.0),
        "best_prob": match.calibrated_prob.get(outcome, 0.0),
        "confirmed_edge": match.confirmed_edge,
        "risk_score": match.risk_score,
        "bus_score": match.bus_score,
        "historical_n": match.historical_n,
        "kick_off": match.kick_off.isoformat(),
        "created_at": datetime.utcnow().isoformat(),
    }

    get_client().upsert(
        collection_name="match_predictions",
        points=[PointStruct(id=point_id, vector=vector, payload=payload)],
    )
    logger.debug(f"Stored prediction {point_id} for '{match.display_name}'")
    return point_id


def store_outcome(prediction_id: str, match_id: str, actual_result: str,
                   predicted_prob: float, market: str) -> None:
    """
    Store the resolved outcome in 'match_outcomes'.
    Called nightly by the results tracker after matches finish.
    """
    was_correct = _evaluate_correct(actual_result, market)
    brier = round((predicted_prob - (1.0 if was_correct else 0.0)) ** 2, 4)

    point_id = str(uuid.uuid4())
    payload = {
        "prediction_id": prediction_id,
        "match_id": match_id,
        "actual_result": actual_result,
        "market": market,
        "was_correct": was_correct,
        "predicted_prob": predicted_prob,
        "brier": brier,
        "resolved_at": datetime.utcnow().isoformat(),
    }

    # Embed a short result summary for semantic recall
    vector = embed(f"outcome match {match_id} result {actual_result}")

    get_client().upsert(
        collection_name="match_outcomes",
        points=[PointStruct(id=point_id, vector=vector, payload=payload)],
    )
    logger.debug(f"Stored outcome for prediction {prediction_id}: {actual_result}, correct={was_correct}")


def store_failure(match: Match, outcome: MatchOutcome) -> None:
    """
    Store a high-confidence loss or high-EV failure in 'failure_cases'.
    Used for systematic failure clustering.
    """
    if not match.context:
        return

    prediction_outcome = match.recommended_outcome
    confidence = match.calibrated_prob.get(prediction_outcome, 0.0)

    if confidence < 0.75 and match.confirmed_edge < 0.08:
        return  # Only store notable failures

    point_id = str(uuid.uuid4())
    vector = embed(match.context.context_summary)
    payload = {
        "prediction_id": outcome.prediction_id,
        "match_id": match.id,
        "predicted_outcome": prediction_outcome,
        "actual_result": outcome.actual_result,
        "confidence_at_prediction": confidence,
        "edge_at_prediction": match.confirmed_edge,
        "bus_score": match.bus_score,
        "flags": match.flags,
        "failure_type": "high_confidence" if confidence >= 0.85 else "high_edge",
        "created_at": datetime.utcnow().isoformat(),
    }

    get_client().upsert(
        collection_name="failure_cases",
        points=[PointStruct(id=point_id, vector=vector, payload=payload)],
    )
    logger.debug(f"Stored failure case for '{match.display_name}'")


def _evaluate_correct(actual_result: str, market: str) -> bool:
    """Determine if our selection was correct given the actual result."""
    if market == "dnb":
        return actual_result in ("home", "away")   # draw = stake returned, not a loss
    if market == "over_1_5":
        return actual_result == "over"
    if market == "corners":
        return actual_result == "over"
    return True   # Caller sets actual_result to the outcome we backed
