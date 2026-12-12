"""FastAPI application entry point for SentinelAI."""
import json
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.api import routes
from app.api.routes import AppRuntimeState, router
from app.core.config import settings
from app.core.logger import logger
from app.core.stream import LogStreamBus
from app.ml.dataset import generate_training_logs
from app.ml.pipeline import AnomalyPipeline
from app.rag.chunker import RunbookChunker
from app.rag.rca_agent import RCAAgent
from app.rag.reranker import CrossEncoderReranker
from app.rag.retriever import HybridRetriever


def _load_eval_reports() -> dict:
    reports = {}
    for key, filename in (
        ("anomaly_detection", "eval_anomaly_report.json"),
        ("hybrid_rag", "eval_rag_report.json"),
    ):
        path = settings.ARTIFACTS_DIR / filename
        if path.exists():
            try:
                reports[key] = json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                pass
    return reports


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialize ML/DL anomaly pipeline, Hybrid RAG index, and stream bus."""
    settings.ensure_directories()
    logger.info("Starting SentinelAI backend...")

    pipeline = AnomalyPipeline()
    if not pipeline.load():
        logger.info("No pre-trained artifacts found. Training baseline models on synthetic normal logs...")
        normal_logs = generate_training_logs(num_lines=1500)
        pipeline.train_from_normal_logs(normal_logs, epochs=10)
        pipeline.save()

    chunker = RunbookChunker()
    chunks = chunker.load_directory(settings.KNOWLEDGE_BASE_DIR)
    retriever = HybridRetriever()
    if chunks:
        retriever.index(chunks)

    reranker = CrossEncoderReranker()
    reranker._ensure_scorer()
    rca_agent = RCAAgent(retriever=retriever, reranker=reranker)
    stream_bus = LogStreamBus()

    routes.runtime_state = AppRuntimeState(
        pipeline=pipeline,
        rca_agent=rca_agent,
        stream_bus=stream_bus,
        eval_reports=_load_eval_reports(),
    )

    yield

    logger.info("Shutting down SentinelAI backend...")
    routes.runtime_state = None


app = FastAPI(
    title="SentinelAI",
    description="Real-Time Log Anomaly Detection & Hybrid RAG Root-Cause Agent",
    version="1.0.0",
    lifespan=lifespan,
)

if origin := settings.FRONTEND_ORIGIN.strip().rstrip("/"):
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[origin],
        allow_methods=["GET", "POST"],
        allow_headers=["Authorization", "Content-Type"],
    )

app.include_router(router)

# Serve built React frontend in single-container deployments (e.g. Hugging Face Spaces)
_STATIC_DIR = Path(os.getenv("STATIC_DIR", settings.BASE_DIR / "static"))
if _STATIC_DIR.exists() and (_STATIC_DIR / "index.html").exists():
    assets_dir = _STATIC_DIR / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=assets_dir), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    async def serve_spa(full_path: str):
        return FileResponse(_STATIC_DIR / "index.html")
