"""Optionally rerank retrieved plots in Qwen's own embedding space."""

from collections import OrderedDict
from hashlib import sha256
from threading import Lock

import numpy as np

from ..errors import ModelUnavailable
from ..models import Movie


QUERY_PROMPT = "Instruct: Given a movie preference query, retrieve movie plots that match its themes.\nQuery: "
MODEL_REVISION = "97b0c614be4d77ee51c0cef4e5f07c00f9eb65b3"


class QwenCandidateReranker:
    """Load once on first use and cache a bounded set of candidate plot vectors."""

    def __init__(self, model_name: str = "Qwen/Qwen3-Embedding-0.6B", *,
                 revision: str | None = MODEL_REVISION, model: object | None = None):
        self.model_name = model_name
        self.revision = revision
        self._model = model
        self._lock = Lock()
        self._vectors: OrderedDict[tuple[str, str], np.ndarray] = OrderedDict()

    def _encode(self, texts: list[str], *, prompt: str) -> np.ndarray:
        encoded = self._model.encode(
            texts, prompt=prompt, batch_size=4, normalize_embeddings=True,
            convert_to_numpy=True, show_progress_bar=False,
        )
        vectors = np.asarray(encoded, dtype=np.float32)
        if (vectors.ndim != 2 or vectors.shape[0] != len(texts)
                or vectors.shape[1] == 0 or not np.isfinite(vectors).all()):
            raise ValueError("Invalid reranking embeddings.")
        norms = np.linalg.norm(vectors, axis=1, keepdims=True)
        if not np.isfinite(norms).all() or np.any(norms == 0):
            raise ValueError("Invalid reranking embedding norms.")
        return vectors / norms

    def rerank(self, query: str, candidates: list[Movie]) -> list[Movie]:
        if not candidates:
            return []
        with self._lock:
            try:
                if self._model is None:
                    from sentence_transformers import SentenceTransformer
                    self._model = SentenceTransformer(self.model_name, revision=self.revision)
                    self._model.max_seq_length = 8192
                keys = [(movie.movie_id, sha256(movie.plot.encode("utf-8")).hexdigest())
                        for movie in candidates]
                missing = {key: movie.plot for key, movie in zip(keys, candidates)
                           if key not in self._vectors}
                if missing:
                    vectors = self._encode(list(missing.values()), prompt="")
                    self._vectors.update(zip(missing, vectors))
                query_vector = self._encode([query], prompt=QUERY_PROMPT)[0]
                plots = np.stack([self._vectors[key] for key in keys])
                scores = plots @ query_vector
                for key in keys:
                    self._vectors.move_to_end(key)
                while len(self._vectors) > 256:
                    self._vectors.popitem(last=False)
                ranked = sorted(zip(candidates, scores), key=lambda item: float(item[1]), reverse=True)
                return [movie.model_copy(update={"similarity": float(score)}) for movie, score in ranked]
            except Exception as exc:
                raise ModelUnavailable("Qwen reranking is temporarily unavailable.") from exc

    def close(self) -> None:
        with self._lock:
            self._vectors.clear()
            self._model = None
