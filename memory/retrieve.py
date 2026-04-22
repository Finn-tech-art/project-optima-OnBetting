from __future__ import annotations
from datetime import datetime
from loguru import logger
from memory.client import get_client
from memory.embedder import embed
from memory.decay import temporal_weight


async def get_similar_matches(context_text: str, limit: int = 15) -> list[dict]:
    """
    Query Qdrant 'match_predictions' for the nearest neighbours to context_text.
    Cross-references with 'match_outcomes' to attach resolved results.
    Applies temporal decay weighting.
    """
    if not context_text.strip():
        return []

    vector = embed(context_text)
    client = get_client()

    try:
        results = client.search(
            collection_name="match_predictions",
            query_vector=vector,
            limit=limit,
            with_payload=True,
        )
    except Exception as e:
        logger.error(f"Qdrant search failed: {e}")
        return []

    enriched = []
    for hit in results:
        payload = hit.payload or {}
        prediction_id = payload.get("prediction_id", "")
        outcome = _fetch_outcome(prediction_id)

        created_at_str = payload.get("created_at", "")
        try:
            created_at = datetime.fromisoformat(created_at_str)
            age_weight = temporal_weight(created_at)
        except Exception:
            age_weight = 0.5

        enriched.append({
            **payload,
            "outcome": outcome,
            "similarity_score": round(hit.score, 4),
            "age_weight": age_weight,
        })

    return enriched


def _fetch_outcome(prediction_id: str) -> dict | None:
    """Retrieve the outcome record for a given prediction_id."""
    if not prediction_id:
        return None
    try:
        results = get_client().scroll(
            collection_name="match_outcomes",
            scroll_filter={
                "must": [{"key": "prediction_id", "match": {"value": prediction_id}}]
            },
            limit=1,
            with_payload=True,
        )
        points = results[0]
        return points[0].payload if points else None
    except Exception:
        return None


def compute_historical_stats(similar: list[dict]) -> dict:
    """
    From similar historical matches with resolved outcomes, compute:
      - win_rate: weighted by age and similarity
      - n: number of resolved similar matches
      - error_mean: average brier score for similar matches
    """
    resolved = [s for s in similar if s.get("outcome") is not None]

    if not resolved:
        return {"win_rate": 0.50, "n": 0, "error_mean": None}

    weights = [
        s["age_weight"] * s["similarity_score"]
        for s in resolved
    ]
    total_weight = sum(weights) or 1.0

    wins = [1.0 if s["outcome"].get("was_correct") else 0.0 for s in resolved]
    weighted_win_rate = sum(w * v for w, v in zip(weights, wins)) / total_weight

    briers = [s["outcome"].get("brier", 0.0) for s in resolved if s["outcome"].get("brier") is not None]
    error_mean = round(sum(briers) / len(briers), 4) if briers else None

    return {
        "win_rate": round(weighted_win_rate, 4),
        "n": len(resolved),
        "error_mean": error_mean,
    }


def get_failure_clusters(limit: int = 100) -> list[dict]:
    """Retrieve recent failure cases for cluster analysis."""
    try:
        results = get_client().scroll(
            collection_name="failure_cases",
            limit=limit,
            with_payload=True,
        )
        return [p.payload for p in results[0] if p.payload]
    except Exception as e:
        logger.error(f"Failure cluster fetch failed: {e}")
        return []
