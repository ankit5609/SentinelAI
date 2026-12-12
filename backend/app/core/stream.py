"""Redis Streams log ingestion bus with in-memory fallback for local execution."""
from collections import deque
from typing import Any

from redis import Redis

from app.core.config import settings
from app.core.logger import logger


class LogStreamBus:
    """Publish and read raw logs via Redis Streams, falling back to an in-memory deque."""

    def __init__(self, redis_url: str = settings.REDIS_URL, stream_key: str = settings.REDIS_STREAM_KEY):
        self.redis_url = redis_url
        self.stream_key = stream_key
        self._redis: Redis | None = None
        self._memory_buffer: deque[str] = deque(maxlen=2000)
        self.backend_mode = "memory"
        self._connect()

    def _connect(self) -> None:
        try:
            client = Redis.from_url(self.redis_url, decode_responses=True, socket_connect_timeout=0.5)
            client.ping()
            self._redis = client
            self.backend_mode = "redis"
            logger.info(f"Connected to Redis Streams at {self.redis_url}")
        except Exception:
            self._redis = None
            self.backend_mode = "memory"
            logger.info("Redis unavailable; using thread-safe in-memory stream buffer.")

    def push_logs(self, lines: list[str]) -> int:
        """Append log lines to stream and local rolling window buffer."""
        cleaned = [line.strip() for line in lines if line and line.strip()]
        if not cleaned:
            return 0

        self._memory_buffer.extend(cleaned)
        if self._redis is not None:
            try:
                pipe = self._redis.pipeline()
                for line in cleaned:
                    pipe.xadd(self.stream_key, {"log": line}, maxlen=5000, approximate=True)
                pipe.execute()
            except Exception as exc:
                logger.warning(f"Redis XADD failed, continuing with memory buffer: {exc}")
        return len(cleaned)

    def recent_logs(self, count: int = 20) -> list[str]:
        """Return the most recent `count` log lines from the stream."""
        if self._redis is not None:
            try:
                entries: list[tuple[str, dict[str, Any]]] = self._redis.xrevrange(
                    self.stream_key, count=count
                )
                if entries:
                    return [fields["log"] for _, fields in reversed(entries)]
            except Exception:
                pass
        return list(self._memory_buffer)[-count:]
