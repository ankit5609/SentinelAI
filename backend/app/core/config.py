"""Centralized application configuration for SentinelAI."""
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables or .env."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Paths
    BASE_DIR: Path = Path(__file__).resolve().parent.parent.parent
    INCIDENT_DB: Path | None = None
    DATA_DIR: Path = BASE_DIR / "data"
    ARTIFACTS_DIR: Path = BASE_DIR / "artifacts"
    KNOWLEDGE_BASE_DIR: Path = BASE_DIR / "knowledge_base"
    LOGS_DIR: Path = BASE_DIR / "logs"

    FRONTEND_ORIGIN: str = ""
    DASHBOARD_KEY: str = ""
    INGEST_KEY: str = ""

    # Server
    APP_NAME: str = "SentinelAI"
    APP_ENV: str = "development"
    HOST: str = "0.0.0.0"
    PORT: int = 8000
    LOG_LEVEL: str = "INFO"

    # OpenRouter LLM (OpenAI-compatible client)
    OPENROUTER_API_KEY: str = ""
    OPENROUTER_BASE_URL: str = "https://openrouter.ai/api/v1"
    OPENROUTER_MODEL: str = "meta-llama/llama-3.3-70b-instruct:free"
    OPENROUTER_SITE_URL: str = "http://localhost:5173"
    OPENROUTER_APP_NAME: str = "SentinelAI"
    OPENROUTER_TIMEOUT_SECONDS: float = 30.0

    # Redis Streams
    REDIS_URL: str = "redis://localhost:6379/0"
    REDIS_STREAM_KEY: str = "sentinel:logs"

    # ML & Anomaly Detection
    WINDOW_SIZE: int = 20
    WINDOW_STRIDE: int = 5
    LSTM_EMBED_DIM: int = 64
    LSTM_HIDDEN_DIM: int = 64
    LSTM_NUM_LAYERS: int = 1
    LSTM_EPOCHS: int = 15
    LSTM_BATCH_SIZE: int = 32
    LSTM_LEARNING_RATE: float = 1e-3
    ANOMALY_SIGMA_THRESHOLD: float = 3.0
    ISOLATION_CONTAMINATION: float = 0.05
    PSI_DRIFT_THRESHOLD: float = 0.25

    # Hybrid RAG
    EMBEDDING_MODEL: str = "sentence-transformers/all-MiniLM-L6-v2"
    RERANKER_MODEL: str = "cross-encoder/ms-marco-MiniLM-L-6-v2"
    RAG_TOP_K_RETRIEVE: int = 15
    RAG_TOP_K_RERANK: int = 3
    RRF_K: int = 60

    def ensure_directories(self) -> None:
        """Create required runtime directories if missing."""
        for directory in (
            self.DATA_DIR,
            self.ARTIFACTS_DIR,
            self.KNOWLEDGE_BASE_DIR,
            self.LOGS_DIR,
        ):
            directory.mkdir(parents=True, exist_ok=True)


settings = Settings()
