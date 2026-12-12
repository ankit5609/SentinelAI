"""Benchmark BM25 vs Dense vs Hybrid RRF vs Cross-Encoder Reranker on operations runbooks."""

import json
import sys
import time
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parent.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.core.config import settings
from app.rag.chunker import RunbookChunker
from app.rag.reranker import CrossEncoderReranker
from app.rag.retriever import HybridRetriever

EVAL_QUERIES = [
    {
        "query": "Container killed with exit_code=137 after GC pause time exceeded 500ms Java heap space",
        "expected_doc": "jvm_oom_runbook",
    },
    {
        "query": "HikariPool connection acquire timeout active=20/20 ShareLock transaction rolled back",
        "expected_doc": "postgres_deadlock_runbook",
    },
    {
        "query": "Error 111 connecting to 10.24.2.15:6379 CircuitBreaker OPEN for session store",
        "expected_doc": "redis_connection_runbook",
    },
    {
        "query": "DataXceiver IOException CRC32C mismatch ChecksumException blk_987123 marked corrupt",
        "expected_doc": "hdfs_block_corruption_runbook",
    },
    {
        "query": "Liveness probe HTTP 503 failed container restarting CrashLoopBackOff exit_code=1",
        "expected_doc": "k8s_crashloop_runbook",
    },
    {
        "query": "Heartbeat thread missed max.poll.interval.ms member evicted CommitFailedException group rebalanced",
        "expected_doc": "kafka_consumer_lag_runbook",
    },
    {
        "query": "Upstream microservice returning HTTP 504 gateway timeout under burst traffic",
        "expected_doc": "api_gateway_timeout_runbook",
    },
    {
        "query": "SSLHandshakeException PKIX path building failed expired ingress cert",
        "expected_doc": "tls_certificate_runbook",
    },
    # Paraphrased / semantic-heavy queries where lexical overlap alone is weak
    {
        "query": "pods keep dying due to memory limit reached during heavy batch processing",
        "expected_doc": "jvm_oom_runbook",
    },
    {
        "query": "two database writes blocking each other waiting on locks simultaneously",
        "expected_doc": "postgres_deadlock_runbook",
    },
    {
        "query": "message broker keeps dropping workers and re-assigning partitions repeatedly",
        "expected_doc": "kafka_consumer_lag_runbook",
    },
    {
        "query": "distributed storage block replica corrupted on disk needs fsck check",
        "expected_doc": "hdfs_block_corruption_runbook",
    },
    {
        "query": "RAS KERNEL FATAL data TLB error interrupt machine check L3 parity error",
        "expected_doc": "bgl_kernel_hardware_runbook",
    },
    {
        "query": "RAS APP FATAL ciod failed to read message prefix on control stream signal 11",
        "expected_doc": "bgl_io_ciod_runbook",
    },
]

EVAL_QUERIES.extend(
    [
        {
            "query": "Old generation stays full after every major collection",
            "expected_doc": "jvm_oom_runbook",
        },
        {
            "query": "orders service spends most of its time collecting garbage before dying",
            "expected_doc": "jvm_oom_runbook",
        },
        {
            "query": "SQLSTATE 40P01 when updating inventory",
            "expected_doc": "postgres_deadlock_runbook",
        },
        {
            "query": "two transfers acquire account rows in opposite order and one is aborted",
            "expected_doc": "postgres_deadlock_runbook",
        },
        {
            "query": "cache client ECONNREFUSED on port 6379",
            "expected_doc": "redis_connection_runbook",
        },
        {
            "query": "login sessions unavailable after cache primary failover",
            "expected_doc": "redis_connection_runbook",
        },
        {
            "query": "NameNode reports missing replicas with bad checksums",
            "expected_doc": "hdfs_block_corruption_runbook",
        },
        {
            "query": "one DataNode serves different bytes for the same block",
            "expected_doc": "hdfs_block_corruption_runbook",
        },
        {
            "query": "kubectl shows restart count climbing every minute",
            "expected_doc": "k8s_crashloop_runbook",
        },
        {
            "query": "new pod starts then exits repeatedly after a bad config rollout",
            "expected_doc": "k8s_crashloop_runbook",
        },
        {
            "query": "consumer offsets falling behind latest partition offsets",
            "expected_doc": "kafka_consumer_lag_runbook",
        },
        {
            "query": "workers cannot drain topic backlog after deployment",
            "expected_doc": "kafka_consumer_lag_runbook",
        },
        {
            "query": "edge proxy times out waiting for upstream headers",
            "expected_doc": "api_gateway_timeout_runbook",
        },
        {
            "query": "slow backend requests fail at the load balancer after thirty seconds",
            "expected_doc": "api_gateway_timeout_runbook",
        },
        {
            "query": "x509 unknown authority after cert rotation",
            "expected_doc": "tls_certificate_runbook",
        },
        {
            "query": "browser distrusts the site because the intermediate chain is incomplete",
            "expected_doc": "tls_certificate_runbook",
        },
        {
            "query": "compute node reports uncorrectable memory ECC",
            "expected_doc": "bgl_kernel_hardware_runbook",
        },
        {
            "query": "processor exception in kernel with cache parity faults",
            "expected_doc": "bgl_kernel_hardware_runbook",
        },
        {
            "query": "ciod socket closed while reading control channel",
            "expected_doc": "bgl_io_ciod_runbook",
        },
        {
            "query": "Blue Gene IO daemon loses contact with compute ranks",
            "expected_doc": "bgl_io_ciod_runbook",
        },
    ]
)


def _score_rankings(
    ranked_docs_per_query: list[list[str]], expected_docs: list[str], avg_latency_ms: float
) -> dict:
    recall_1 = 0
    recall_3 = 0
    mrr_sum = 0.0

    for doc_ids, target in zip(ranked_docs_per_query, expected_docs):
        # Deduplicate preserving order so Recall@K measures unique runbooks
        deduped = list(dict.fromkeys(doc_ids))
        if deduped[:1] == [target]:
            recall_1 += 1
        if target in deduped[:3]:
            recall_3 += 1
        if target in deduped:
            rank = deduped.index(target) + 1
            mrr_sum += 1.0 / rank

    n = len(expected_docs)
    return {
        "recall_at_1": round(recall_1 / n, 4),
        "recall_at_3": round(recall_3 / n, 4),
        "mrr": round(mrr_sum / n, 4),
        "avg_latency_ms": round(avg_latency_ms, 2),
    }


def run_rag_evaluation(save_report: bool = True) -> dict:
    """Evaluate BM25, Dense Vector, Hybrid RRF, and Hybrid + Cross-Encoder Reranker."""
    chunker = RunbookChunker()
    chunks = chunker.load_directory(settings.KNOWLEDGE_BASE_DIR)
    retriever = HybridRetriever()
    retriever.index(chunks)
    reranker = CrossEncoderReranker()

    expected = [item["expected_doc"] for item in EVAL_QUERIES]
    results = {}

    for mode in ("bm25", "dense", "hybrid"):
        t0 = time.perf_counter()
        ranked_docs = []
        for item in EVAL_QUERIES:
            hits = retriever.retrieve(item["query"], top_k=10, mode=mode)
            ranked_docs.append([h.chunk.doc_id for h in hits])
        avg_ms = ((time.perf_counter() - t0) * 1000.0) / len(EVAL_QUERIES)
        results[mode] = _score_rankings(ranked_docs, expected, avg_ms)

    t0 = time.perf_counter()
    reranked_docs = []
    for item in EVAL_QUERIES:
        hits = retriever.retrieve(item["query"], top_k=15, mode="hybrid")
        top = reranker.rerank(item["query"], hits, top_k=5, deduplicate_docs=True)
        reranked_docs.append([h.chunk.doc_id for h in top])
    avg_rerank_ms = ((time.perf_counter() - t0) * 1000.0) / len(EVAL_QUERIES)
    results["hybrid_plus_cross_encoder"] = _score_rankings(reranked_docs, expected, avg_rerank_ms)

    report = {
        "num_queries": len(EVAL_QUERIES),
        "num_indexed_chunks": len(chunks),
        "retrieval_comparison": results,
    }

    if save_report:
        settings.ensure_directories()
        out_path = settings.ARTIFACTS_DIR / "eval_rag_report.json"
        out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

    return report


if __name__ == "__main__":
    print(json.dumps(run_rag_evaluation(save_report=True), indent=2))
