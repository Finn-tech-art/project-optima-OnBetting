from __future__ import annotations
from loguru import logger

_model = None
MODEL_NAME = "all-MiniLM-L6-v2"


def get_embedder():
    """Lazy-load the MiniLM model (downloads once, ~80MB, CPU-only)."""
    global _model
    if _model is None:
        logger.info(f"Loading embedding model: {MODEL_NAME}")
        from sentence_transformers import SentenceTransformer
        _model = SentenceTransformer(MODEL_NAME)
        logger.info("Embedding model loaded")
    return _model


def embed(text: str) -> list[float]:
    """Return a 384-dim embedding vector for `text`."""
    if not text or not text.strip():
        return [0.0] * 384
    return get_embedder().encode(text, normalize_embeddings=True).tolist()


def embed_batch(texts: list[str]) -> list[list[float]]:
    """Batch embed for efficiency."""
    if not texts:
        return []
    clean = [t if t and t.strip() else " " for t in texts]
    return get_embedder().encode(clean, normalize_embeddings=True).tolist()
