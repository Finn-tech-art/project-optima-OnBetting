from __future__ import annotations
from pathlib import Path
from loguru import logger
from qdrant_client import QdrantClient
from qdrant_client.models import Distance, VectorParams, PayloadSchemaType
from config.settings import settings

EMBEDDING_DIM = 384          # all-MiniLM-L6-v2 output dimension
COLLECTIONS = {
    "match_predictions": EMBEDDING_DIM,
    "match_outcomes":    EMBEDDING_DIM,
    "failure_cases":     EMBEDDING_DIM,
}

_client: QdrantClient | None = None


def get_client() -> QdrantClient:
    """Return the singleton local Qdrant client (no Docker required)."""
    global _client
    if _client is None:
        Path(settings.qdrant_path).mkdir(parents=True, exist_ok=True)
        _client = QdrantClient(path=settings.qdrant_path)
        _init_collections(_client)
        logger.info(f"Qdrant initialised at {settings.qdrant_path}")
    return _client


def _init_collections(client: QdrantClient) -> None:
    existing = {c.name for c in client.get_collections().collections}
    for name, dim in COLLECTIONS.items():
        if name not in existing:
            client.create_collection(
                collection_name=name,
                vectors_config=VectorParams(size=dim, distance=Distance.COSINE),
            )
            logger.info(f"Qdrant: created collection '{name}'")


def collection_count(name: str) -> int:
    try:
        return get_client().count(collection_name=name).count
    except Exception:
        return 0
