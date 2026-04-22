from __future__ import annotations
import pytest
from datetime import datetime, timedelta
from unittest.mock import patch, MagicMock

from memory.decay import temporal_weight
from memory.embedder import embed, embed_batch
from analytics.calibration import log_loss, reliability_buckets


# ── Decay ─────────────────────────────────────────────────────────────────────

class TestDecay:

    def test_fresh_record_near_one(self):
        w = temporal_weight(datetime.utcnow())
        assert w > 0.99

    def test_old_record_lower_weight(self):
        old = datetime.utcnow() - timedelta(days=90)
        w = temporal_weight(old)
        assert w < 0.50

    def test_very_old_near_zero(self):
        ancient = datetime.utcnow() - timedelta(days=365)
        w = temporal_weight(ancient)
        assert w < 0.03

    def test_higher_lambda_decays_faster(self):
        date = datetime.utcnow() - timedelta(days=30)
        w_slow = temporal_weight(date, lambda_=0.005)
        w_fast = temporal_weight(date, lambda_=0.05)
        assert w_fast < w_slow

    def test_string_iso_input_works(self):
        ts = (datetime.utcnow() - timedelta(days=10)).isoformat()
        w = temporal_weight(ts)
        assert 0.0 < w < 1.0

    def test_weight_in_valid_range(self):
        for days in [0, 7, 30, 90, 180, 365]:
            d = datetime.utcnow() - timedelta(days=days)
            w = temporal_weight(d)
            assert 0.0 <= w <= 1.0, f"Weight out of range for {days} days: {w}"


# ── Embedder ──────────────────────────────────────────────────────────────────

class TestEmbedder:

    def test_embed_returns_384_dims(self):
        v = embed("Arsenal vs Chelsea, Premier League match")
        assert len(v) == 384

    def test_embed_all_floats(self):
        v = embed("test text")
        assert all(isinstance(x, float) for x in v)

    def test_embed_empty_string_returns_zeros(self):
        v = embed("")
        assert len(v) == 384
        assert all(x == 0.0 for x in v)

    def test_different_texts_different_vectors(self):
        v1 = embed("Arsenal wins at home")
        v2 = embed("Bayern Munich dominates Bundesliga")
        assert v1 != v2

    def test_similar_texts_similar_vectors(self):
        import math
        v1 = embed("Arsenal home win Premier League")
        v2 = embed("Arsenal victory at home in Premier League")
        # Cosine similarity should be > 0.7 for similar texts
        dot = sum(a * b for a, b in zip(v1, v2))
        mag1 = math.sqrt(sum(a ** 2 for a in v1))
        mag2 = math.sqrt(sum(b ** 2 for b in v2))
        cosine = dot / (mag1 * mag2) if mag1 and mag2 else 0.0
        assert cosine > 0.70

    def test_batch_embed_length_matches(self):
        texts = ["match one", "match two", "match three"]
        vectors = embed_batch(texts)
        assert len(vectors) == 3
        for v in vectors:
            assert len(v) == 384


# ── Calibration ───────────────────────────────────────────────────────────────

class TestCalibration:

    def test_log_loss_perfect_predictions(self):
        probs = [0.99, 0.99, 0.99]
        actuals = [1, 1, 1]
        loss = log_loss(probs, actuals)
        assert loss < 0.02

    def test_log_loss_terrible_predictions(self):
        probs = [0.01, 0.01, 0.01]
        actuals = [1, 1, 1]
        loss = log_loss(probs, actuals)
        assert loss > 3.0

    def test_log_loss_empty_returns_nan(self):
        import math
        loss = log_loss([], [])
        assert math.isnan(loss)

    def test_reliability_buckets_structure(self):
        probs  = [0.1, 0.2, 0.5, 0.7, 0.9, 0.85, 0.15, 0.45]
        actuals = [0,   0,   1,   1,   1,   1,    0,    0]
        buckets = reliability_buckets(probs, actuals)
        assert len(buckets) > 0
        for b in buckets:
            assert "bucket" in b
            assert "mean_predicted" in b
            assert "actual_rate" in b
            assert "count" in b
            assert 0.0 <= b["actual_rate"] <= 1.0

    def test_reliability_error_range(self):
        probs  = [0.85, 0.82, 0.88, 0.90]
        actuals = [1, 1, 1, 1]
        buckets = reliability_buckets(probs, actuals)
        for b in buckets:
            assert b["calibration_error"] >= 0.0
