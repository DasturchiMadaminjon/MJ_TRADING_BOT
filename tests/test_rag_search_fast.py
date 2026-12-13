"""utils/rag_engine.py: qidiruv tez (vektorlashtirilgan), har doim matn qaytaradi."""

import time
from unittest.mock import MagicMock, patch

import numpy as np

from utils.rag_engine import RAGEngine

KEY = "AIza" + "x" * 35


def make_engine(tmp_path, embedding):
    with patch("utils.rag_engine.genai.Client") as client_cls:
        client = client_cls.return_value
        resp = MagicMock()
        resp.embeddings = [MagicMock(values=list(embedding))]
        client.models.embed_content.return_value = resp
        engine = RAGEngine(
            api_keys=KEY,
            k_base_dir=str(tmp_path / "kb"),
            index_file=str(tmp_path / "idx.json"),
        )
    engine.client = client
    return engine


def test_top_k_is_ordered_by_cosine_similarity(tmp_path):
    engine = make_engine(tmp_path, [1.0, 0.0])
    engine.documents = ["far", "near", "mid"]
    engine.embeddings = [
        np.array([0.0, 1.0]),
        np.array([1.0, 0.1]),
        np.array([1.0, 1.0]),
    ]
    out = engine.search("q", top_k=2)
    assert out.index("near") < out.index("mid")
    assert "far" not in out


def test_zero_vector_does_not_crash(tmp_path):
    engine = make_engine(tmp_path, [1.0, 0.0])
    engine.documents = ["zero", "ok"]
    engine.embeddings = [np.array([0.0, 0.0]), np.array([1.0, 0.0])]
    assert "ok" in engine.search("q", top_k=1)


def test_search_always_returns_text_even_when_every_key_fails(tmp_path):
    engine = make_engine(tmp_path, [1.0, 0.0])
    engine.documents = ["d"]
    engine.embeddings = [np.array([1.0, 0.0])]
    engine.keys = ["k1", "k2"]
    engine._rotate_key = lambda: True  # har urinishda "keyingi kalit"ga o'tadi
    engine.client.models.embed_content.side_effect = Exception("429 RESOURCE_EXHAUSTED")
    out = engine.search("q")
    assert isinstance(out, str)


def test_search_over_many_chunks_is_fast_once_warm(tmp_path):
    rng = np.random.default_rng(0)
    engine = make_engine(tmp_path, rng.normal(size=128))
    n = 30000
    engine.documents = [f"doc{i}" for i in range(n)]
    engine.embeddings = [row for row in rng.normal(size=(n, 128))]
    engine.search("warm-up")  # matritsa bir marta quriladi
    start = time.perf_counter()
    for _ in range(3):
        engine.search("q")
    per_call = (time.perf_counter() - start) / 3
    assert per_call < 0.08, f"qidiruv sekin: {per_call:.3f}s"


def test_cache_follows_changes_to_the_index(tmp_path):
    engine = make_engine(tmp_path, [1.0, 0.0])
    engine.documents = ["a"]
    engine.embeddings = [np.array([1.0, 0.0])]
    assert "a" in engine.search("q", top_k=1)
    engine.documents = ["a", "b"]
    engine.embeddings = [np.array([0.0, 1.0]), np.array([1.0, 0.0])]
    assert "b" in engine.search("q", top_k=1)
