"""Hybrid Retriever combining BM25 lexical search, FAISS dense vectors, and RRF."""
import re
from dataclasses import dataclass
from typing import Protocol

import faiss
import numpy as np
from rank_bm25 import BM25Okapi

from app.core.config import settings
from app.core.logger import logger
from app.rag.chunker import RunbookChunk


class TextEmbedder(Protocol):
    """Protocol for dense text embedding backends."""

    def encode(self, texts: list[str]) -> np.ndarray:
        """Return L2-normalized float32 embeddings of shape (N, D)."""
        ...


class SentenceTransformerEmbedder:
    """Dense embedder backed by HuggingFace SentenceTransformers."""

    def __init__(self, model_name: str = settings.EMBEDDING_MODEL):
        from sentence_transformers import SentenceTransformer

        self.model_name = model_name
        self._model = SentenceTransformer(model_name)

    def encode(self, texts: list[str]) -> np.ndarray:
        vectors = self._model.encode(
            texts,
            convert_to_numpy=True,
            normalize_embeddings=True,
            show_progress_bar=False,
        )
        return np.asarray(vectors, dtype=np.float32)


@dataclass(slots=True)
class RetrievedChunk:
    """Retrieved runbook chunk with individual and fused retrieval scores."""

    chunk: RunbookChunk
    rrf_score: float
    bm25_rank: int | None = None
    dense_rank: int | None = None
    rerank_score: float | None = None


class HybridRetriever:
    """BM25 + FAISS Dense Vector Hybrid Search with Reciprocal Rank Fusion (RRF)."""

    _TOKEN_PATTERN = re.compile(r"[A-Za-z0-9_.\-:]+")

    def __init__(self, embedder: TextEmbedder | None = None, rrf_k: int = settings.RRF_K):
        self.embedder = embedder
        self.rrf_k = rrf_k
        self.chunks: list[RunbookChunk] = []
        self._bm25: BM25Okapi | None = None
        self._faiss_index: faiss.IndexFlatIP | None = None

    def _ensure_embedder(self) -> TextEmbedder:
        if self.embedder is None:
            logger.info(f"Loading dense embedding model: {settings.EMBEDDING_MODEL}")
            self.embedder = SentenceTransformerEmbedder(settings.EMBEDDING_MODEL)
        return self.embedder

    @classmethod
    def tokenize(cls, text: str) -> list[str]:
        """Tokenize text while preserving error identifiers and CamelCase/snake_case tokens."""
        raw_tokens = cls._TOKEN_PATTERN.findall(text)
        tokens: list[str] = []
        for tok in raw_tokens:
            low = tok.lower()
            tokens.append(low)
            # Also split CamelCase or dotted class names (e.g., OutOfMemoryError -> out, memory, error)
            sub = re.findall(r"[A-Z]?[a-z]+|[A-Z]+(?=[A-Z]|$)|\d+", tok)
            if len(sub) > 1:
                tokens.extend(s.lower() for s in sub)
        return tokens

    def index(self, chunks: list[RunbookChunk]) -> None:
        """Build BM25 and FAISS vector indices over runbook chunks."""
        if not chunks:
            raise ValueError("Cannot index empty runbook chunks.")

        self.chunks = chunks
        tokenized_corpus = [self.tokenize(c.full_text) for c in chunks]
        self._bm25 = BM25Okapi(tokenized_corpus)

        embedder = self._ensure_embedder()
        embeddings = embedder.encode([c.full_text for c in chunks])
        if embeddings.ndim != 2 or embeddings.shape[0] != len(chunks):
            raise ValueError("Unexpected embedding shape from embedder.")

        # Ensure L2 normalization so inner product equals cosine similarity
        faiss.normalize_L2(embeddings)
        dim = embeddings.shape[1]
        self._faiss_index = faiss.IndexFlatIP(dim)
        self._faiss_index.add(embeddings)
        logger.info(f"Indexed {len(chunks)} runbook chunks into BM25 + FAISS (dim={dim})")

    def retrieve_bm25(self, query: str, top_k: int = 10) -> list[tuple[int, float]]:
        """Return top_k (chunk_idx, bm25_score) pairs."""
        if self._bm25 is None:
            raise RuntimeError("HybridRetriever is not indexed.")
        q_tokens = self.tokenize(query)
        scores = self._bm25.get_scores(q_tokens)
        top_indices = np.argsort(scores)[::-1][:top_k]
        return [(int(idx), float(scores[idx])) for idx in top_indices if scores[idx] > 0]

    def retrieve_dense(self, query: str, top_k: int = 10) -> list[tuple[int, float]]:
        """Return top_k (chunk_idx, cosine_similarity) pairs from FAISS."""
        if self._faiss_index is None:
            raise RuntimeError("HybridRetriever is not indexed.")
        embedder = self._ensure_embedder()
        q_vec = embedder.encode([query])
        faiss.normalize_L2(q_vec)
        k = min(top_k, len(self.chunks))
        scores, indices = self._faiss_index.search(q_vec, k)
        return [
            (int(idx), float(score))
            for idx, score in zip(indices[0], scores[0])
            if idx >= 0
        ]

    def retrieve(
        self,
        query: str,
        top_k: int = settings.RAG_TOP_K_RETRIEVE,
        mode: str = "hybrid",
    ) -> list[RetrievedChunk]:
        """
        Retrieve top_k chunks using 'bm25', 'dense', or 'hybrid' (Reciprocal Rank Fusion).
        """
        if not self.chunks:
            return []

        bm25_hits = self.retrieve_bm25(query, top_k=top_k) if mode in {"bm25", "hybrid"} else []
        dense_hits = self.retrieve_dense(query, top_k=top_k) if mode in {"dense", "hybrid"} else []

        bm25_ranks = {idx: rank for rank, (idx, _) in enumerate(bm25_hits, start=1)}
        dense_ranks = {idx: rank for rank, (idx, _) in enumerate(dense_hits, start=1)}

        fused_scores: dict[int, float] = {}
        for idx, rank in bm25_ranks.items():
            fused_scores[idx] = fused_scores.get(idx, 0.0) + (1.0 / (self.rrf_k + rank))
        for idx, rank in dense_ranks.items():
            fused_scores[idx] = fused_scores.get(idx, 0.0) + (1.0 / (self.rrf_k + rank))

        sorted_indices = sorted(fused_scores.keys(), key=lambda i: fused_scores[i], reverse=True)
        return [
            RetrievedChunk(
                chunk=self.chunks[idx],
                rrf_score=float(fused_scores[idx]),
                bm25_rank=bm25_ranks.get(idx),
                dense_rank=dense_ranks.get(idx),
            )
            for idx in sorted_indices[:top_k]
        ]
