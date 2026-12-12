"""Unit tests for runbook chunker, Hybrid RAG retriever, Cross-Encoder reranker, and OpenRouter RCA agent."""
import json
from types import SimpleNamespace

import numpy as np

from app.core.config import settings
from app.ml.pipeline import WindowScoringResult
from app.rag.chunker import RunbookChunker
from app.rag.rca_agent import RCAAgent
from app.rag.reranker import CrossEncoderReranker
from app.rag.retriever import HybridRetriever


class DeterministicTestEmbedder:
    """Fast deterministic bag-of-characters/keywords embedder for unit tests."""

    _KEYWORDS = ("oom", "memory", "heap", "postgres", "deadlock", "redis", "kafka", "hdfs", "checksum", "k8s")

    def encode(self, texts: list[str]) -> np.ndarray:
        vecs = np.zeros((len(texts), len(self._KEYWORDS) + 1), dtype=np.float32)
        for i, txt in enumerate(texts):
            low = txt.lower()
            for j, kw in enumerate(self._KEYWORDS):
                vecs[i, j] = float(low.count(kw))
            vecs[i, -1] = 0.1
            norm = np.linalg.norm(vecs[i])
            if norm > 0:
                vecs[i] /= norm
        return vecs


class DeterministicPairScorer:
    """Simple lexical overlap scorer simulating CrossEncoder for unit tests."""

    def predict(self, pairs: list[tuple[str, str]]) -> list[float]:
        scores = []
        for q, doc in pairs:
            q_set = set(q.lower().split())
            d_set = set(doc.lower().split())
            scores.append(float(len(q_set & d_set)))
        return scores


class FakeOpenAIClient:
    """Mock OpenAI/OpenRouter client returning structured JSON including one hallucinated log line."""

    def __init__(self, response_payload: dict):
        self.payload = response_payload
        self.chat = SimpleNamespace(
            completions=SimpleNamespace(create=self._create)
        )

    def _create(self, **kwargs):
        msg = SimpleNamespace(content=json.dumps(self.payload))
        return SimpleNamespace(choices=[SimpleNamespace(message=msg)])


def _sample_window_result() -> WindowScoringResult:
    return WindowScoringResult(
        window_id="win_test_1",
        is_anomaly=True,
        ensemble_score=0.91,
        iso_score=0.84,
        iso_anomaly=True,
        lstm_loss=3.85,
        lstm_score=0.95,
        lstm_anomaly=True,
        lstm_threshold=1.20,
        error_ratio=0.35,
        unk_ratio=0.10,
        template_ids=["E1", "E2", "E_UNK"],
        raw_logs=[
            "2026-12-12 10:00:01 INFO api.Gateway: OK",
            "2026-12-12 10:00:02 ERROR worker.OrderProcessor: java.lang.OutOfMemoryError: Java heap space",
            "2026-12-12 10:00:03 FATAL k8s.PodMonitor: Container order-worker OOMKilled exit_code=137",
        ],
        latency_ms=8.5,
    )


def test_chunker_and_hybrid_retrieval_finds_relevant_runbook():
    chunker = RunbookChunker()
    chunks = chunker.load_directory(settings.KNOWLEDGE_BASE_DIR)
    assert len(chunks) >= 8

    retriever = HybridRetriever(embedder=DeterministicTestEmbedder())
    retriever.index(chunks)
    reranker = CrossEncoderReranker(scorer=DeterministicPairScorer())

    hits = retriever.retrieve("OutOfMemoryError Java heap space OOMKilled exit_code=137", top_k=10, mode="hybrid")
    top = reranker.rerank("OutOfMemoryError Java heap space OOMKilled", hits, top_k=3)

    assert len(top) >= 1
    assert top[0].chunk.doc_id == "jvm_oom_runbook"


def test_rca_agent_deterministic_fallback_without_api_key():
    chunker = RunbookChunker()
    chunks = chunker.load_directory(settings.KNOWLEDGE_BASE_DIR)
    retriever = HybridRetriever(embedder=DeterministicTestEmbedder())
    retriever.index(chunks)
    reranker = CrossEncoderReranker(scorer=DeterministicPairScorer())

    agent = RCAAgent(retriever=retriever, reranker=reranker)
    report = agent.analyze(_sample_window_result())

    assert not report.used_llm
    assert report.cited_runbooks == ["jvm_oom_runbook"]
    assert report.grounding_score == 1.0
    assert len(report.remediation_steps) >= 1


def test_rca_agent_openrouter_and_hallucination_guardrail():
    chunker = RunbookChunker()
    chunks = chunker.load_directory(settings.KNOWLEDGE_BASE_DIR)
    retriever = HybridRetriever(embedder=DeterministicTestEmbedder())
    retriever.index(chunks)
    reranker = CrossEncoderReranker(scorer=DeterministicPairScorer())

    # Include one genuine log line and one fabricated line + one invalid runbook ID
    fake_client = FakeOpenAIClient(
        {
            "root_cause": "JVM heap exhausted due to unpaginated batch load.",
            "severity": "CRITICAL",
            "category": "Memory Exhaustion",
            "evidence_log_lines": [
                "2026-12-12 10:00:02 ERROR worker.OrderProcessor: java.lang.OutOfMemoryError: Java heap space",
                "FABRICATED_LOG_LINE_THAT_DOES_NOT_EXIST",
            ],
            "remediation_steps": ["Set -XX:MaxRAMPercentage=75.0", "Paginate batch queries"],
            "cited_runbooks": ["jvm_oom_runbook", "nonexistent_runbook"],
            "confidence_score": 0.94,
        }
    )

    agent = RCAAgent(retriever=retriever, reranker=reranker, client=fake_client)
    report = agent.analyze(_sample_window_result())

    assert report.used_llm is True
    assert "FABRICATED_LOG_LINE_THAT_DOES_NOT_EXIST" not in report.evidence_log_lines
    assert "nonexistent_runbook" not in report.cited_runbooks
    assert "jvm_oom_runbook" in report.cited_runbooks
    assert report.grounding_score == 0.5  # 2 of 4 proposed claims verified
