"""Cross-Encoder reranker for precision refinement of hybrid RAG candidates."""
from typing import Protocol

from app.core.config import settings
from app.core.logger import logger
from app.rag.retriever import RetrievedChunk


class PairScorer(Protocol):
    """Protocol for cross-encoder (query, document) pair scorers."""

    def predict(self, pairs: list[tuple[str, str]]) -> list[float]:
        ...


class CrossEncoderReranker:
    """Rerank hybrid retrieval candidates using a Cross-Encoder model."""

    def __init__(self, model_name: str = settings.RERANKER_MODEL, scorer: PairScorer | None = None):
        self.model_name = model_name
        self._scorer = scorer

    def _ensure_scorer(self) -> PairScorer:
        if self._scorer is None:
            from sentence_transformers import CrossEncoder

            logger.info(f"Loading Cross-Encoder reranker: {self.model_name}")
            self._scorer = CrossEncoder(self.model_name)
        return self._scorer

    def rerank(
        self,
        query: str,
        candidates: list[RetrievedChunk],
        top_k: int = settings.RAG_TOP_K_RERANK,
        deduplicate_docs: bool = True,
    ) -> list[RetrievedChunk]:
        """Score (query, chunk) pairs with Cross-Encoder and return top_k chunks."""
        if not candidates:
            return []

        scorer = self._ensure_scorer()
        pairs = [(query, c.chunk.full_text) for c in candidates]
        scores = scorer.predict(pairs)

        scored: list[RetrievedChunk] = []
        for cand, score in zip(candidates, scores):
            cand.rerank_score = float(score)
            scored.append(cand)

        scored.sort(key=lambda c: c.rerank_score if c.rerank_score is not None else -1e9, reverse=True)

        if not deduplicate_docs:
            return scored[:top_k]

        # Keep highest-scoring chunk per doc_id so LLM gets diverse runbooks
        unique: list[RetrievedChunk] = []
        seen_docs: set[str] = set()
        for item in scored:
            if item.chunk.doc_id in seen_docs:
                continue
            seen_docs.add(item.chunk.doc_id)
            unique.append(item)
            if len(unique) >= top_k:
                break
        return unique
