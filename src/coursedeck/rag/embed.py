"""Dense embeddings (BAAI/bge-m3) and cross-encoder reranking (BAAI/bge-reranker-v2-m3),
both with on-disk caches.

Embeddings are cached by the hash of model + text in data/rag/index/embeddings.npz
(float16), rerank scores by the hash of model + query + text in data/rag/index/rerank.json.
The caches are committed: rebuilding the index, re-running the retrieval eval or CI needs no
model download as long as the chunks and questions are unchanged. A text missing from the
cache loads the model (GPU if available) and is added to the cache.
"""

import hashlib
import json
import os
import time
from pathlib import Path

import numpy as np

INDEX_DIR = Path("data/rag/index")
EMBED_MODEL = "BAAI/bge-m3"
RERANK_MODEL = "BAAI/bge-reranker-v2-m3"


def _key(*parts: str) -> str:
    return hashlib.sha1("\x1f".join(parts).encode()).hexdigest()


def _device() -> str:
    import torch

    return "cuda" if torch.cuda.is_available() else "cpu"


class Embedder:
    def __init__(self, model: str = EMBED_MODEL, cache: Path = INDEX_DIR / "embeddings.npz"):
        self.model_name, self.cache_path = model, cache
        self._model = None
        self.load_s = 0.0  # time the model took to load (0 until it is first needed)
        self._cache: dict[str, np.ndarray] = {}
        if cache.exists():
            data = np.load(cache)
            self._cache = dict(zip(data["keys"].tolist(), data["vectors"], strict=True))
        self.dirty = False

    def _load(self):
        if self._model is None:
            os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
            from sentence_transformers import SentenceTransformer

            t0 = time.perf_counter()
            self._model = SentenceTransformer(self.model_name, device=_device())
            self.load_s = time.perf_counter() - t0
        return self._model

    def encode(self, texts: list[str], batch_size: int = 32) -> np.ndarray:
        """L2-normalized float32 vectors, one row per text."""
        keys = [_key(self.model_name, t) for t in texts]
        todo = sorted({i for i, k in enumerate(keys) if k not in self._cache},
                      key=lambda i: len(texts[i]))  # similar lengths batch faster
        if todo:
            vecs = self._load().encode([texts[i] for i in todo], batch_size=batch_size,
                                       normalize_embeddings=True, convert_to_numpy=True)
            for i, v in zip(todo, vecs, strict=True):
                self._cache[keys[i]] = v.astype(np.float16)
            self.dirty = True
        return np.stack([self._cache[k].astype(np.float32) for k in keys])

    def warm(self) -> None:
        """Load the model and run it once (the first inference is the slow one), without
        touching the cache: a service start-up, so that no request pays for it."""
        self._load().encode(["warm-up"], convert_to_numpy=True)

    def save(self, keep: set[str] | None = None) -> None:
        """Write the cache; `keep` (texts) drops entries that are no longer used."""
        if keep is not None:
            wanted = {_key(self.model_name, t) for t in keep}
            if set(self._cache) - wanted:
                self._cache = {k: v for k, v in self._cache.items() if k in wanted}
                self.dirty = True
        if not self.dirty:
            return
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        keys = sorted(self._cache)
        np.savez_compressed(self.cache_path, keys=np.array(keys),
                            vectors=np.stack([self._cache[k] for k in keys]))
        self.dirty = False


class Reranker:
    def __init__(self, model: str = RERANK_MODEL, cache: Path = INDEX_DIR / "rerank.json"):
        self.model_name, self.cache_path = model, cache
        self._model = None
        self.load_s = 0.0
        self._cache: dict[str, float] = (json.loads(cache.read_text(encoding="utf-8"))
                                         if cache.exists() else {})
        self.dirty = False

    def _load(self):
        if self._model is None:
            os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
            from sentence_transformers import CrossEncoder

            t0 = time.perf_counter()
            self._model = CrossEncoder(self.model_name, device=_device())
            self.load_s = time.perf_counter() - t0
        return self._model

    def score(self, query: str, texts: list[str]) -> list[float]:
        """Relevance score per text (sigmoid of the cross-encoder logit, 0..1)."""
        keys = [_key(self.model_name, query, t) for t in texts]
        todo = [i for i, k in enumerate(keys) if k not in self._cache]
        if todo:
            scores = self._load().predict([(query, texts[i]) for i in todo], batch_size=16)
            for i, s in zip(todo, scores, strict=True):
                self._cache[keys[i]] = round(float(s), 6)
            self.dirty = True
        return [self._cache[k] for k in keys]

    def warm(self) -> None:
        """Load the model and score one pair, without touching the cache (see Embedder)."""
        self._load().predict([("warm-up", "model load")])

    def save(self) -> None:
        if self.dirty:
            self.cache_path.parent.mkdir(parents=True, exist_ok=True)
            self.cache_path.write_text(json.dumps(self._cache, sort_keys=True), encoding="utf-8",
                                       newline="\n")
            self.dirty = False
