"""FastAPI HTTP and WebSocket routes for SentinelAI."""

import asyncio
import hashlib
import json
import random
import secrets
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from fastapi import APIRouter, Depends, Header, HTTPException, WebSocket, WebSocketDisconnect

from app.api.schemas import (
    AnalyzeLogsRequest,
    HealthResponse,
    IngestLogsRequest,
    SimulateRequest,
)
from app.core.config import settings
from app.core.incidents import IncidentStore
from app.core.stream import LogStreamBus
from app.ml.dataset import _ANOMALY_SCENARIOS, _NORMAL_FLOW_TEMPLATES, _render_line
from app.ml.pipeline import AnomalyPipeline
from app.rag.rca_agent import RCAAgent

router = APIRouter()


def valid(token: str, key: str) -> bool:
    if key.startswith("sha256:"):
        return len(token) >= 32 and secrets.compare_digest(
            hashlib.sha256(token.encode()).hexdigest().encode(), key[7:].encode()
        )
    return len(key) >= 32 and secrets.compare_digest(token.encode(), key.encode())


def require_dashboard(authorization: str = Header("")):
    if not authorization.startswith("Bearer ") or not valid(
        authorization[7:], settings.DASHBOARD_KEY
    ):
        raise HTTPException(401, "Dashboard key required.")


def require_sender(authorization: str = Header("")):
    if (
        authorization.startswith("Bearer ")
        and settings.INGEST_KEY != settings.DASHBOARD_KEY
        and valid(authorization[7:], settings.INGEST_KEY)
    ):
        return
    require_dashboard(authorization)


@dataclass
class AppRuntimeState:
    """Shared application state initialized during FastAPI lifespan."""

    pipeline: AnomalyPipeline
    rca_agent: RCAAgent
    stream_bus: LogStreamBus
    incidents: IncidentStore = field(init=False)

    def __post_init__(self):
        self.incidents = IncidentStore(
            settings.INCIDENT_DB or self.pipeline.artifacts_dir / "incidents.sqlite3"
        )

    ws_clients: set[WebSocket] = field(default_factory=set)
    eval_reports: dict[str, Any] = field(default_factory=dict)

    async def broadcast(self, payload: dict[str, Any]) -> None:
        if not self.ws_clients:
            return
        dead: list[WebSocket] = []
        message = json.dumps(payload)
        for ws in list(self.ws_clients):
            try:
                await ws.send_text(message)
            except (WebSocketDisconnect, OSError, RuntimeError):
                dead.append(ws)
        for ws in dead:
            self.ws_clients.discard(ws)


runtime_state: AppRuntimeState | None = None


def get_state() -> AppRuntimeState:
    if runtime_state is None:
        raise HTTPException(status_code=503, detail="SentinelAI runtime is not initialized.")
    return runtime_state


@router.get("/api/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    """Service readiness and component health check."""
    state = get_state()
    api_key = settings.OPENROUTER_API_KEY.strip()
    openrouter_ok = bool(api_key and api_key != "your_openrouter_api_key_here")
    return HealthResponse(
        status="healthy",
        pipeline_ready=state.pipeline.is_ready,
        rag_chunks_indexed=len(state.rca_agent.retriever.chunks),
        stream_backend=state.stream_bus.backend_mode,
        openrouter_configured=openrouter_ok,
        openrouter_model=settings.OPENROUTER_MODEL,
    )


@router.post("/api/analyze", dependencies=[Depends(require_dashboard)])
async def analyze_logs(req: AnalyzeLogsRequest) -> dict[str, Any]:
    """Run Drain3 parsing, Isolation Forest + PyTorch LSTM scoring, and Hybrid RAG RCA."""
    state = get_state()
    if not state.pipeline.is_ready:
        raise HTTPException(status_code=503, detail="Anomaly models are not trained yet.")

    scored = await asyncio.to_thread(
        state.pipeline.score_raw_logs,
        req.logs,
        use_session_windows=req.use_session_windows,
        record_drift=True,
    )

    analyzed_windows: list[dict[str, Any]] = []
    anomaly_count = 0

    for win_res in scored:
        rca_dict: dict[str, Any] | None = None
        if win_res.is_anomaly:
            anomaly_count += 1
            if req.run_rca:
                report = await asyncio.to_thread(state.rca_agent.analyze, win_res)
                rca_dict = report.model_dump()
                incident = {
                    "timestamp": datetime.now(UTC).isoformat(),
                    "window_id": win_res.window_id,
                    "ensemble_score": round(win_res.ensemble_score, 4),
                    "rca": rca_dict,
                }
                await asyncio.to_thread(state.incidents.add, incident)

        analyzed_windows.append({"window": win_res.to_dict(), "rca": rca_dict})

    return {
        "total_windows": len(analyzed_windows),
        "anomalies_detected": anomaly_count,
        "results": analyzed_windows,
        "drift_summary": state.pipeline.drift_monitor.get_summary(),
    }


@router.post("/api/ingest", dependencies=[Depends(require_sender)])
async def ingest_logs(req: IngestLogsRequest) -> dict[str, Any]:
    """Push logs to Redis Stream / buffer, score the latest rolling window, and notify WebSockets."""
    state = get_state()
    if not state.pipeline.is_ready:
        raise HTTPException(status_code=503, detail="Anomaly models are not trained yet.")

    # Score only this submission. Shared buffers may contain unrelated services.
    pushed = await asyncio.to_thread(state.stream_bus.push_logs, req.logs)
    scored = await asyncio.to_thread(
        state.pipeline.score_raw_logs, req.logs, use_session_windows=False, record_drift=True
    )

    latest = scored[-1] if scored else None
    rca_dict: dict[str, Any] | None = None
    if latest and latest.is_anomaly:
        report = await asyncio.to_thread(state.rca_agent.analyze, latest)
        rca_dict = report.model_dump()
        await asyncio.to_thread(
            state.incidents.add,
            {
                "timestamp": datetime.now(UTC).isoformat(),
                "window_id": latest.window_id,
                "source": req.source,
                "ensemble_score": round(latest.ensemble_score, 4),
                "rca": rca_dict,
            },
        )

    payload = {
        "event": "window_scored",
        "source": req.source,
        "timestamp": datetime.now(UTC).isoformat(),
        "event_id": uuid4().hex,
        "ingested_count": pushed,
        "window": latest.to_dict() if latest else None,
        "rca": rca_dict,
        "metrics": state.pipeline.drift_monitor.get_summary(),
    }
    await state.broadcast(payload)
    return payload


@router.post("/api/simulate", dependencies=[Depends(require_dashboard)])
async def simulate_incident(req: SimulateRequest) -> dict[str, Any]:
    """Generate and ingest realistic normal or anomalous logs for live demonstrations."""
    rng = random.Random()
    now = datetime.now(UTC)
    lines: list[str] = []

    if req.scenario == "normal":
        for i in range(settings.WINDOW_SIZE):
            tpl = _NORMAL_FLOW_TEMPLATES[i % len(_NORMAL_FLOW_TEMPLATES)]
            lines.append(_render_line(tpl, rng, now))
    elif req.scenario in _ANOMALY_SCENARIOS:
        anom_tpls = _ANOMALY_SCENARIOS[req.scenario]
        for i in range(settings.WINDOW_SIZE):
            if 6 <= i < 6 + len(anom_tpls):
                tpl = anom_tpls[i - 6]
            elif i >= 6 + len(anom_tpls) and i % 3 == 0:
                # Replay the failure sequence in order so warning-only repeats cannot hide the incident.
                tpl = anom_tpls[(i // 3 + 1) % len(anom_tpls)]
            else:
                tpl = _NORMAL_FLOW_TEMPLATES[i % len(_NORMAL_FLOW_TEMPLATES)]
            lines.append(_render_line(tpl, rng, now))
    else:
        raise HTTPException(
            status_code=400,
            detail=f"Unknown scenario '{req.scenario}'. Valid: normal, {', '.join(_ANOMALY_SCENARIOS.keys())}",
        )

    return await ingest_logs(IngestLogsRequest(logs=lines, source="simulator"))


@router.get("/api/incidents", dependencies=[Depends(require_dashboard)])
async def list_incidents() -> dict[str, Any]:
    """Return most recent detected anomalies and their Root-Cause Analysis reports."""
    state = get_state()
    return {"incidents": await asyncio.to_thread(state.incidents.recent)}


@router.get("/api/benchmarks")
async def benchmarks():
    return get_state().eval_reports


@router.get("/api/metrics", dependencies=[Depends(require_dashboard)])
async def get_metrics() -> dict[str, Any]:
    """Expose live model performance, PSI drift indicators, and offline evaluation benchmarks."""
    state = get_state()
    return {
        "live_telemetry": state.pipeline.drift_monitor.get_summary(),
        "model_info": {
            "vocab_size": state.pipeline.parser.vocab_size,
            "lstm_threshold": round(state.pipeline.lstm_detector.threshold, 4)
            if state.pipeline.lstm_detector
            else None,
            "rag_chunks_indexed": len(state.rca_agent.retriever.chunks),
            "stream_backend": state.stream_bus.backend_mode,
        },
        "offline_benchmarks": state.eval_reports,
    }


@router.websocket("/ws/logs")
async def websocket_logs(websocket: WebSocket) -> None:
    """WebSocket channel streaming real-time scored windows and anomaly alerts."""
    state = get_state()
    await websocket.accept()
    try:
        key = await asyncio.wait_for(websocket.receive_text(), timeout=8)
    except (TimeoutError, WebSocketDisconnect, KeyError):
        await websocket.close(code=1008)
        return
    if not valid(key, settings.DASHBOARD_KEY):
        await websocket.close(code=1008)
        return
    state.ws_clients.add(websocket)
    try:
        await websocket.send_text(
            json.dumps(
                {
                    "event": "connected",
                    "metrics": state.pipeline.drift_monitor.get_summary(),
                }
            )
        )
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        state.ws_clients.discard(websocket)
