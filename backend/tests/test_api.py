"""FastAPI endpoint integration tests for SentinelAI."""

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import routes
from app.api.routes import AppRuntimeState, router
from app.core.config import settings
from app.core.stream import LogStreamBus
from app.ml.dataset import generate_training_logs
from app.ml.pipeline import AnomalyPipeline
from app.rag.chunker import RunbookChunker
from app.rag.rca_agent import RCAAgent
from app.rag.reranker import CrossEncoderReranker
from app.rag.retriever import HybridRetriever
from tests.test_rag_agent import DeterministicPairScorer, DeterministicTestEmbedder


@pytest.fixture(autouse=True)
def credentials(monkeypatch):
    monkeypatch.setattr(settings, "DASHBOARD_KEY", "a" * 40)
    monkeypatch.setattr(settings, "INGEST_KEY", "b" * 40)
    monkeypatch.setattr(settings, "INCIDENT_DB", None)
    monkeypatch.setattr(settings, "OPENROUTER_API_KEY", "")


def _create_test_client(tmp_path) -> TestClient:
    pipeline = AnomalyPipeline(artifacts_dir=tmp_path)
    pipeline.train_from_normal_logs(generate_training_logs(num_lines=300, seed=1), epochs=4)

    chunks = RunbookChunker().load_directory(settings.KNOWLEDGE_BASE_DIR)
    retriever = HybridRetriever(embedder=DeterministicTestEmbedder())
    retriever.index(chunks)
    reranker = CrossEncoderReranker(scorer=DeterministicPairScorer())
    rca_agent = RCAAgent(retriever=retriever, reranker=reranker)

    test_app = FastAPI()
    test_app.include_router(router)
    routes.runtime_state = AppRuntimeState(
        pipeline=pipeline,
        rca_agent=rca_agent,
        stream_bus=LogStreamBus(redis_url="redis://127.0.0.1:63999/0"),
    )
    return TestClient(test_app, headers={"Authorization": "Bearer " + "a" * 40})


def test_health_metrics_and_simulation_endpoints(tmp_path):
    client = _create_test_client(tmp_path)

    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["pipeline_ready"] is True

    sim_ok = client.post("/api/simulate", json={"scenario": "normal"})
    assert sim_ok.status_code == 200
    assert sim_ok.json()["window"] is not None

    sim_oom = client.post("/api/simulate", json={"scenario": "jvm_oom"})
    assert sim_oom.status_code == 200
    body = sim_oom.json()
    assert body["window"]["is_anomaly"] is True
    assert body["rca"] is not None
    assert "jvm_oom_runbook" in body["rca"]["cited_runbooks"]

    incidents = client.get("/api/incidents")
    assert incidents.status_code == 200
    assert len(incidents.json()["incidents"]) >= 1

    metrics = client.get("/api/metrics")
    assert metrics.status_code == 200
    assert "psi_score" in metrics.json()["live_telemetry"]


def test_analyze_endpoint_detects_postgres_deadlock(tmp_path):
    client = _create_test_client(tmp_path)
    logs = [
        "2026-12-12 10:15:00 INFO api.GatewayFilter: Routed GET /api/v1/orders/12 status=200 latency=12ms client=10.24.1.5",
        "2026-12-12 10:15:01 WARN db.HikariPool: Connection acquire timeout after 3000ms active=20/20 pending=18",
        "2026-12-12 10:15:02 ERROR db.PostgresExecutor: ERROR: deadlock detected while waiting for ShareLock on transaction 9921",
        "2026-12-12 10:15:03 ERROR service.PaymentService: CannotAcquireLockException rolling back transaction order_id=12345678-4b21-9c10-8122-123456789012",
    ]
    resp = client.post("/api/analyze", json={"logs": logs, "run_rca": True})
    assert resp.status_code == 200
    data = resp.json()
    assert data["anomalies_detected"] == 1
    assert data["results"][0]["rca"]["cited_runbooks"] == ["postgres_deadlock_runbook"]


def test_persistent_history(tmp_path):
    from app.core.incidents import IncidentStore

    path = tmp_path / "state" / "test.db"
    store = IncidentStore(path)
    store.add({"window_id": "first"})
    store.add({"window_id": "second"})
    assert [r["window_id"] for r in IncidentStore(path).recent()] == ["second", "first"]


def test_bgl_split_and_label_removal(tmp_path):
    from app.ml.dataset import load_bgl_split

    source = tmp_path / "BGL.log"
    source.write_text("- train\nALERT excluded\n- a\nFATAL b\n- c\n- d\n- ignored\n")
    train, windows = load_bgl_split(source, 2, 4, 2, 2)
    assert train == ["train"]
    assert [(w.raw_logs, w.label) for w in windows] == [(["a", "b"], 1), (["c", "d"], 0)]


def test_private_access_and_isolated_batches(tmp_path):
    from starlette.websockets import WebSocketDisconnect

    client = _create_test_client(tmp_path)
    client.headers.clear()
    for route in ("incidents", "metrics"):
        assert client.get("/api/" + route).status_code == 401
    with client.websocket_connect("/ws/logs") as ws:
        ws.send_text("b" * 40)
        with pytest.raises(WebSocketDisconnect):
            ws.receive_json()
    client.headers["Authorization"] = "Bearer " + "b" * 40
    assert client.get("/api/incidents").status_code == 401
    assert client.post("/api/analyze", json={"logs": ["test"]}).status_code == 401
    for lines in [[" "], ["x"] * 21]:
        assert client.post("/api/ingest", json={"logs": lines}).status_code == 422
    with client.websocket_connect("/ws/logs") as ws:
        ws.send_text("a" * 40)
        assert ws.receive_json()["event"] == "connected"
        for name in ["first", "second"]:
            lines = ["INFO " + name]
            result = client.post("/api/ingest", json={"source": name, "logs": lines}).json()
            assert result["window"]["raw_logs"] == lines
            assert ws.receive_json()["source"] == name


def test_cloud_key_digest():
    import hashlib

    key = "x" * 48
    stored = "sha256:" + hashlib.sha256(key.encode()).hexdigest()
    assert routes.valid(key, stored)
    assert not routes.valid(stored, stored)
    assert not routes.valid(key + "x", stored)
    assert not routes.valid("", "")
