"""Agentic Root-Cause Analysis (RCA) service powered by OpenRouter & Hybrid RAG."""
import json
import re
from typing import Any

from openai import OpenAI
from pydantic import BaseModel, Field

from app.core.config import settings
from app.core.logger import logger
from app.ml.pipeline import WindowScoringResult
from app.rag.reranker import CrossEncoderReranker
from app.rag.retriever import HybridRetriever, RetrievedChunk


class RCAReport(BaseModel):
    """Structured Root-Cause Analysis response returned by the RCA agent."""

    root_cause: str
    severity: str = Field(description="CRITICAL, HIGH, MEDIUM, or LOW")
    category: str
    evidence_log_lines: list[str]
    remediation_steps: list[str]
    cited_runbooks: list[str]
    confidence_score: float = Field(ge=0.0, le=1.0)
    grounding_score: float = Field(ge=0.0, le=1.0)
    used_llm: bool = False
    model_used: str = ""
    retrieved_chunks: list[dict[str, Any]] = Field(default_factory=list)


class RCAAgent:
    """Two-step diagnostic agent: inspect window telemetry -> Hybrid RAG + Cross-Encoder -> OpenRouter synthesis + hallucination guardrail."""

    def __init__(
        self,
        retriever: HybridRetriever,
        reranker: CrossEncoderReranker | None = None,
        client: OpenAI | None = None,
    ):
        self.retriever = retriever
        self.reranker = reranker or CrossEncoderReranker()
        self._client = client

    def _get_openrouter_client(self) -> OpenAI | None:
        if self._client is not None:
            return self._client
        api_key = settings.OPENROUTER_API_KEY.strip()
        if not api_key or api_key == "your_openrouter_api_key_here":
            return None
        self._client = OpenAI(
            base_url=settings.OPENROUTER_BASE_URL,
            api_key=api_key,
            timeout=settings.OPENROUTER_TIMEOUT_SECONDS,
            default_headers={
                "HTTP-Referer": settings.OPENROUTER_SITE_URL,
                "X-Title": settings.OPENROUTER_APP_NAME,
            },
        )
        return self._client

    def inspect_window(self, window_result: WindowScoringResult) -> dict[str, Any]:
        """Tool 1: Extract high-signal error lines and diagnostic query from an anomalous window."""
        error_lines = [
            line
            for line in window_result.raw_logs
            if re.search(r"\b(FATAL|CRITICAL|ERROR|WARN|WARNING|Exception|OOMKilled)\b", line, re.I)
        ]
        if not error_lines:
            error_lines = window_result.raw_logs[-5:]

        # Build focused retrieval query from high-signal log lines
        query_lines = error_lines[:4]
        retrieval_query = " | ".join(query_lines)

        return {
            "error_lines": error_lines,
            "retrieval_query": retrieval_query,
            "ensemble_score": window_result.ensemble_score,
            "lstm_loss": window_result.lstm_loss,
            "lstm_threshold": window_result.lstm_threshold,
            "iso_score": window_result.iso_score,
            "error_ratio": window_result.error_ratio,
        }

    def retrieve_evidence(self, query: str) -> list[RetrievedChunk]:
        """Tool 2: Run Hybrid Retrieval (BM25 + FAISS + RRF) followed by Cross-Encoder Reranking."""
        candidates = self.retriever.retrieve(
            query=query,
            top_k=settings.RAG_TOP_K_RETRIEVE,
            mode="hybrid",
        )
        return self.reranker.rerank(
            query=query,
            candidates=candidates,
            top_k=settings.RAG_TOP_K_RERANK,
            deduplicate_docs=True,
        )

    def analyze(self, window_result: WindowScoringResult) -> RCAReport:
        """Execute full 2-step diagnostic + OpenRouter synthesis + hallucination guardrail."""
        inspection = self.inspect_window(window_result)
        if not any(re.search(r"\b(error|fatal|critical|exception|failed|failure|timeout|refused|deadlock|oomkilled|panic|crashloopbackoff)\b", line, re.I) for line in window_result.raw_logs):
            return RCAReport(
                root_cause="The model detected an unusual pattern without clear failure evidence. Check for a changed log format or deployment before treating this as an outage.",
                severity="LOW", category="Unusual pattern · unconfirmed",
                evidence_log_lines=inspection["error_lines"][:3],
                remediation_steps=["Compare this window with healthy logs from the same service."],
                cited_runbooks=[], confidence_score=0, grounding_score=0, model_used="evidence-check",
            )
        reranked = self.retrieve_evidence(inspection["retrieval_query"])

        chunk_summaries = [
            {
                "doc_id": r.chunk.doc_id,
                "title": r.chunk.title,
                "section": r.chunk.section,
                "rrf_score": round(r.rrf_score, 4),
                "rerank_score": round(r.rerank_score, 4) if r.rerank_score is not None else None,
            }
            for r in reranked
        ]

        client = self._get_openrouter_client()
        if client is not None and reranked:
            try:
                raw_json = self._call_openrouter(client, window_result, inspection, reranked)
                return self._apply_grounding_guardrail(
                    raw_json,
                    window_result.raw_logs,
                    reranked,
                    chunk_summaries,
                    used_llm=True,
                    model_used=settings.OPENROUTER_MODEL,
                )
            except Exception as exc:
                logger.warning(f"OpenRouter call failed, falling back to deterministic RCA: {exc}")

        return self._deterministic_fallback(
            window_result=window_result,
            inspection=inspection,
            reranked=reranked,
            chunk_summaries=chunk_summaries,
        )

    def _call_openrouter(
        self,
        client: OpenAI,
        window_result: WindowScoringResult,
        inspection: dict[str, Any],
        reranked: list[RetrievedChunk],
    ) -> dict[str, Any]:
        runbook_context = "\n\n---\n\n".join(
            f"[Runbook ID: {r.chunk.doc_id}] {r.chunk.title} ({r.chunk.section})\n{r.chunk.content}"
            for r in reranked
        )
        log_snippet = "\n".join(inspection["error_lines"][:8])

        system_prompt = (
            "You are SentinelAI, a Principal Site Reliability & AI Diagnostics Engineer. "
            "Analyze the anomalous microservice log window strictly using the provided logs and retrieved runbooks. "
            "Do NOT invent log lines or runbook IDs. Respond ONLY with a valid JSON object matching this exact schema:\n"
            "{\n"
            '  "root_cause": "concise technical explanation",\n'
            '  "severity": "CRITICAL | HIGH | MEDIUM | LOW",\n'
            '  "category": "short category label",\n'
            '  "evidence_log_lines": ["exact copied lines from the input logs"],\n'
            '  "remediation_steps": ["actionable step 1", "step 2", "step 3"],\n'
            '  "cited_runbooks": ["exact Runbook IDs from context"],\n'
            '  "confidence_score": 0.0 to 1.0\n'
            "}"
        )
        user_prompt = (
            f"Anomaly Telemetry:\n"
            f"- Ensemble Score: {window_result.ensemble_score:.3f}\n"
            f"- LSTM Reconstruction Loss: {window_result.lstm_loss:.3f} (threshold: {window_result.lstm_threshold:.3f})\n"
            f"- Isolation Forest Score: {window_result.iso_score:.3f}\n\n"
            f"Suspicious Log Lines:\n{log_snippet}\n\n"
            f"Retrieved & Reranked Runbooks:\n{runbook_context}"
        )

        response = client.chat.completions.create(
            model=settings.OPENROUTER_MODEL,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            temperature=0.1,
            max_tokens=700,
        )
        content = response.choices[0].message.content or "{}"
        return self._extract_json(content)

    def _apply_grounding_guardrail(
        self,
        payload: dict[str, Any],
        raw_logs: list[str],
        reranked: list[RetrievedChunk],
        chunk_summaries: list[dict[str, Any]],
        used_llm: bool,
        model_used: str,
    ) -> RCAReport:
        """Verify cited log lines and runbooks actually exist in inputs to prevent hallucinations."""
        valid_doc_ids = {r.chunk.doc_id for r in reranked}
        raw_joined = "\n".join(raw_logs)

        proposed_lines = [str(x).strip() for x in payload.get("evidence_log_lines", []) if str(x).strip()]
        verified_lines = [line for line in proposed_lines if line in raw_joined]

        proposed_docs = [str(x).strip() for x in payload.get("cited_runbooks", []) if str(x).strip()]
        verified_docs = [doc for doc in proposed_docs if doc in valid_doc_ids]

        total_claims = len(proposed_lines) + len(proposed_docs)
        verified_claims = len(verified_lines) + len(verified_docs)
        grounding_score = round(verified_claims / total_claims, 3) if total_claims > 0 else 1.0

        if not verified_lines:
            verified_lines = [line for line in raw_logs if re.search(r"ERROR|FATAL|WARN", line, re.I)][:3]
        if not verified_docs and reranked:
            verified_docs = [reranked[0].chunk.doc_id]

        severity = str(payload.get("severity", "HIGH")).upper()
        if severity not in {"CRITICAL", "HIGH", "MEDIUM", "LOW"}:
            severity = "HIGH"

        confidence = float(payload.get("confidence_score", 0.85))
        confidence = min(max(confidence, 0.0), 1.0)

        return RCAReport(
            root_cause=str(payload.get("root_cause", "Anomalous operational sequence detected.")),
            severity=severity,
            category=str(payload.get("category", "System Anomaly")),
            evidence_log_lines=verified_lines[:5],
            remediation_steps=[str(s) for s in payload.get("remediation_steps", [])][:5]
            or ["Inspect affected service logs and correlate recent deployments."],
            cited_runbooks=verified_docs,
            confidence_score=round(confidence, 3),
            grounding_score=grounding_score,
            used_llm=used_llm,
            model_used=model_used,
            retrieved_chunks=chunk_summaries,
        )

    def _deterministic_fallback(
        self,
        window_result: WindowScoringResult,
        inspection: dict[str, Any],
        reranked: list[RetrievedChunk],
        chunk_summaries: list[dict[str, Any]],
    ) -> RCAReport:
        """Evidence-grounded fallback RCA when OpenRouter API key is not configured."""
        top_chunk = reranked[0].chunk if reranked else None
        if top_chunk is not None:
            steps = self._extract_steps(top_chunk.content)
            root_cause = (
                f"Matched incident pattern '{top_chunk.title}'. "
                f"Elevated anomaly score ({window_result.ensemble_score:.2f}) with "
                f"{int(window_result.error_ratio * 100)}% error/fatal log ratio."
            )
            cited = [top_chunk.doc_id]
            category = top_chunk.title.replace("Runbook:", "").strip()
        else:
            steps = [
                "Inspect highlighted error log lines and correlate with recent deployments.",
                "Check container resource limits, DB pool saturation, and downstream connectivity.",
            ]
            root_cause = (
                f"Sequence anomaly detected (LSTM loss={window_result.lstm_loss:.2f} > "
                f"threshold={window_result.lstm_threshold:.2f})."
            )
            cited = []
            category = "Unclassified Sequence Anomaly"

        severity = "CRITICAL" if window_result.ensemble_score >= 0.8 else "HIGH"
        return RCAReport(
            root_cause=root_cause,
            severity=severity,
            category=category,
            evidence_log_lines=inspection["error_lines"][:4],
            remediation_steps=steps,
            cited_runbooks=cited,
            confidence_score=round(min(0.95, max(0.55, window_result.ensemble_score)), 3),
            grounding_score=1.0,
            used_llm=False,
            model_used="hybrid-rag-fallback",
            retrieved_chunks=chunk_summaries,
        )

    @staticmethod
    def _extract_steps(markdown_content: str) -> list[str]:
        steps = re.findall(r"^\d+\.\s+(.+)$", markdown_content, flags=re.MULTILINE)
        if steps:
            return steps[:4]
        bullets = re.findall(r"^-\s+(.+)$", markdown_content, flags=re.MULTILINE)
        return bullets[:4] or ["Follow matched runbook troubleshooting steps."]

    @staticmethod
    def _extract_json(text: str) -> dict[str, Any]:
        cleaned = text.strip()
        fenced = re.search(r"```(?:json)?\s*(\{.*\})\s*```", cleaned, flags=re.DOTALL)
        if fenced:
            cleaned = fenced.group(1)
        else:
            brace_start = cleaned.find("{")
            brace_end = cleaned.rfind("}")
            if brace_start != -1 and brace_end > brace_start:
                cleaned = cleaned[brace_start : brace_end + 1]
        return json.loads(cleaned)
