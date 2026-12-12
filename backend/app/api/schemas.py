"""Pydantic API schemas for SentinelAI."""

from typing import Any, Annotated
from pydantic import BaseModel, Field, StringConstraints

LogLine = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=8192)]


class AnalyzeLogsRequest(BaseModel):
    """Request body for batch log anomaly detection and optional RCA."""

    logs: list[LogLine] = Field(
        ..., min_length=1, max_length=200, description="Raw log lines to analyze"
    )
    use_session_windows: bool = Field(
        default=False,
        description="Group logs by session/block ID instead of sliding windows",
    )
    run_rca: bool = Field(
        default=True,
        description="Invoke Hybrid RAG + OpenRouter RCA agent on detected anomalies",
    )


class IngestLogsRequest(BaseModel):
    """Request body for streaming log ingestion."""

    logs: list[LogLine] = Field(..., min_length=1, max_length=20)
    source: str = Field(default="application", pattern=r"^[a-zA-Z0-9_.-]{1,64}$")


class SimulateRequest(BaseModel):
    """Request body for live operational incident simulation."""

    scenario: str = Field(
        default="jvm_oom",
        description=(
            "Scenario name: normal, jvm_oom, postgres_deadlock, redis_connection_refused, "
            "hdfs_block_corruption, k8s_crashloop, or kafka_consumer_lag"
        ),
    )


class HealthResponse(BaseModel):
    """Health check response."""

    status: str
    pipeline_ready: bool
    rag_chunks_indexed: int
    stream_backend: str
    openrouter_configured: bool
    openrouter_model: str


class AnalyzeWindowResponse(BaseModel):
    """Combined window scoring and optional RCA report."""

    window: dict[str, Any]
    rca: dict[str, Any] | None = None
