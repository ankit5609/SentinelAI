"""Dataset loader (LogHub HDFS/BGL compatible) and realistic synthetic log stream generator."""
import random
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from app.core.config import settings


@dataclass(slots=True)
class LabeledLogWindow:
    """A labeled window of raw log lines for offline evaluation benchmarks."""

    window_id: str
    raw_logs: list[str]
    label: int  # 0 = Normal, 1 = Anomaly
    scenario: str


_NORMAL_FLOW_TEMPLATES = [
    "{ts} INFO api.GatewayFilter: Routed GET /api/v1/orders/{id} status=200 latency={lat}ms client={ip}",
    "{ts} INFO auth.JwtValidator: Verified session token for user_id={uid} ip={ip}",
    "{ts} INFO service.OrderController: Fetching order details order_id={uuid} cache=HIT",
    "{ts} INFO db.HikariPool: Acquired connection conn_id={id} wait={lat}ms active=4/20",
    "{ts} INFO cache.RedisClient: GET session:{uuid} hit in {lat}ms",
    "{ts} INFO dfs.DataNode: Receiving block blk_{blk} src: /{ip}:50010 dest: /{ip2}:50010",
    "{ts} INFO dfs.FSNamesystem: BLOCK* NameSystem.addStoredBlock: blockMap updated: {ip}:50010 is added to blk_{blk} size {size}",
    "{ts} INFO k8s.Kubelet: Readiness probe succeeded for pod order-service-{pod} namespace=prod",
    "{ts} INFO worker.KafkaConsumer: Committed offset={size} partition=2 topic=orders.events",
]

_ANOMALY_SCENARIOS: dict[str, list[str]] = {
    "jvm_oom": [
        "{ts} WARN jvm.GarbageCollector: GC pause time {lat}ms exceeded threshold 500ms heap=96%",
        "{ts} ERROR worker.OrderProcessor: java.lang.OutOfMemoryError: Java heap space at com.app.BatchLoader.load({id})",
        "{ts} FATAL k8s.PodMonitor: Container order-worker-{pod} OOMKilled exit_code=137 memory_limit=512Mi",
    ],
    "postgres_deadlock": [
        "{ts} WARN db.HikariPool: Connection acquire timeout after 3000ms active=20/20 pending=18",
        "{ts} ERROR db.PostgresExecutor: ERROR: deadlock detected while waiting for ShareLock on transaction {id}",
        "{ts} ERROR service.PaymentService: CannotAcquireLockException rolling back transaction order_id={uuid}",
    ],
    "redis_connection_refused": [
        "{ts} WARN cache.RedisClient: Command timeout on key session:{uuid} after 2000ms",
        "{ts} ERROR cache.RedisCluster: ConnectionRefusedError: Error 111 connecting to {ip}:6379. Connection refused.",
        "{ts} ERROR api.GatewayFilter: CircuitBreaker OPEN for redis-session-store fallback triggered",
    ],
    "hdfs_block_corruption": [
        "{ts} WARN dfs.DataNode$DataXceiver: IOException in DataXceiver for blk_{blk} from {ip}:50010",
        "{ts} ERROR dfs.DataNode: ChecksumException: Checksum error at blk_{blk} offset={size} expected=0x7fa1 actual=0x001b",
        "{ts} ERROR dfs.FSNamesystem: Block blk_{blk} marked corrupt on datanode {ip}:50010",
    ],
    "k8s_crashloop": [
        "{ts} WARN k8s.Kubelet: Liveness probe failed for pod payment-api-{pod}: HTTP probe failed with statuscode: 503",
        "{ts} ERROR k8s.ContainerRuntime: Container payment-api crashed with exit_code=1 restart_count=6",
        "{ts} FATAL k8s.Scheduler: Back-off restarting failed container payment-api in pod payment-api-{pod} CrashLoopBackOff",
    ],
    "kafka_consumer_lag": [
        "{ts} WARN worker.KafkaConsumer: Heartbeat thread failed to send poll within max.poll.interval.ms=30000",
        "{ts} ERROR worker.KafkaGroupCoordinator: Member consumer-{uuid} kicked out of consumer group billing-workers",
        "{ts} ERROR service.BillingWorker: CommitFailedException: Offset commit cannot be completed since group rebalanced",
    ],
}


def _render_line(template: str, rng: random.Random, ts: datetime) -> str:
    return template.format(
        ts=ts.strftime("%Y-%m-%d %H:%M:%S"),
        id=rng.randint(1000, 99999),
        lat=rng.randint(2, 45) if "ERROR" not in template and "WARN" not in template else rng.randint(600, 4500),
        ip=f"10.24.{rng.randint(1, 10)}.{rng.randint(10, 240)}",
        ip2=f"10.24.{rng.randint(1, 10)}.{rng.randint(10, 240)}",
        uid=rng.randint(100, 5000),
        uuid=f"{rng.randint(10000000, 99999999):08x}-4b21-9c10-8122-{rng.randint(100000000000, 999999999999):012x}",
        blk=rng.randint(1000000000, 9999999999),
        size=rng.randint(4096, 67108864),
        pod=f"{rng.randint(10000, 99999)}",
    )


def generate_training_logs(num_lines: int = 3000, seed: int = 42) -> list[str]:
    """Generate clean normal production microservice + HDFS logs for baseline training."""
    rng = random.Random(seed)
    base_ts = datetime(2026, 12, 1, 9, 0, 0)
    logs: list[str] = []
    for i in range(num_lines):
        # Follow deterministic repeating operational cycles so sequence models learn real transitions
        tpl = _NORMAL_FLOW_TEMPLATES[i % len(_NORMAL_FLOW_TEMPLATES)]
        if rng.random() < 0.15:
            tpl = rng.choice(_NORMAL_FLOW_TEMPLATES)
        logs.append(_render_line(tpl, rng, base_ts + timedelta(seconds=i)))
    return logs


def generate_benchmark_windows(
    num_normal: int = 120,
    num_anomaly: int = 40,
    window_size: int = 20,
    seed: int = 99,
) -> list[LabeledLogWindow]:
    """Generate labeled normal and anomalous windows across 6 real failure modes for evaluation."""
    rng = random.Random(seed)
    base_ts = datetime(2026, 12, 10, 12, 0, 0)
    windows: list[LabeledLogWindow] = []

    for i in range(num_normal):
        lines = [
            _render_line(
                _NORMAL_FLOW_TEMPLATES[(i + j) % len(_NORMAL_FLOW_TEMPLATES)],
                rng,
                base_ts + timedelta(seconds=i * 20 + j),
            )
            for j in range(window_size)
        ]
        windows.append(
            LabeledLogWindow(
                window_id=f"bench_norm_{i}",
                raw_logs=lines,
                label=0,
                scenario="normal",
            )
        )

    scenario_names = list(_ANOMALY_SCENARIOS.keys())
    for i in range(num_anomaly):
        scenario = scenario_names[i % len(scenario_names)]
        anom_templates = _ANOMALY_SCENARIOS[scenario]
        lines = []
        inject_start = rng.randint(4, max(4, window_size - len(anom_templates) - 2))
        for j in range(window_size):
            ts = base_ts + timedelta(seconds=5000 + i * 20 + j)
            if inject_start <= j < inject_start + len(anom_templates):
                tpl = anom_templates[j - inject_start]
            elif j >= inject_start + len(anom_templates) and rng.random() < 0.5:
                tpl = rng.choice(anom_templates)
            else:
                tpl = _NORMAL_FLOW_TEMPLATES[(i + j) % len(_NORMAL_FLOW_TEMPLATES)]
            lines.append(_render_line(tpl, rng, ts))

        windows.append(
            LabeledLogWindow(
                window_id=f"bench_anom_{i}",
                raw_logs=lines,
                label=1,
                scenario=scenario,
            )
        )

    rng.shuffle(windows)
    return windows


def load_loghub_file(path: Path, max_lines: int = 50000) -> list[str]:
    """Load raw lines from a LogHub .log file (e.g., HDFS.log or BGL.log)."""
    target = path if path.is_absolute() else settings.DATA_DIR / path
    if not target.exists():
        raise FileNotFoundError(f"Log file not found: {target}")
    lines: list[str] = []
    with open(target, "r", encoding="utf-8", errors="ignore") as f:
        for idx, line in enumerate(f):
            if idx >= max_lines:
                break
            stripped = line.strip()
            if stripped:
                lines.append(stripped)
    return lines


def load_bgl_split(
    bgl_path: Path | None = None,
    train_lines: int = 100000,
    test_lines: int = 200000,
    window_size: int = 20,
    stride: int = 20,
) -> tuple[list[str], list[LabeledLogWindow]]:
    """
    Load real LogHub Blue Gene/L (BGL) logs with a strict chronological split.

    - Strips the leading ground-truth tag ('-' vs '<ALERT_TAG>') from every line
      so there is zero target leakage into Drain3, Isolation Forest, or LSTM.
    - Returns:
      1. normal_train_logs: chronologically first `train_lines` filtered to normal ('-') lines.
      2. test_windows: strictly held-out subsequent `test_lines` grouped into labeled windows
         (label=1 if any line in the window is an anomaly, else 0).
    """
    target = bgl_path or (settings.DATA_DIR / "raw" / "BGL.log")
    if not target.exists():
        raise FileNotFoundError(f"BGL dataset not found at {target}")

    normal_train_logs: list[str] = []
    test_buffer: list[tuple[str, int, str]] = []  # (raw_without_label, label, alert_tag)

    with open(target, "r", encoding="utf-8", errors="ignore") as f:
        for idx, line in enumerate(f):
            if idx >= train_lines + test_lines:
                break
            stripped = line.strip()
            if not stripped:
                continue
            parts = stripped.split(maxsplit=1)
            if len(parts) < 2:
                continue
            tag, payload = parts[0], parts[1]
            is_anom = 0 if tag == "-" else 1

            if idx < train_lines:
                if is_anom == 0:
                    normal_train_logs.append(payload)
            else:
                test_buffer.append((payload, is_anom, tag))

    test_windows: list[LabeledLogWindow] = []
    for w_idx, start in enumerate(range(0, len(test_buffer) - window_size + 1, stride)):
        chunk = test_buffer[start : start + window_size]
        raw_chunk = [item[0] for item in chunk]
        tags = [item[2] for item in chunk if item[1] == 1]
        label = 1 if tags else 0
        scenario = tags[0] if tags else "normal"
        test_windows.append(
            LabeledLogWindow(
                window_id=f"bgl_test_{w_idx}",
                raw_logs=raw_chunk,
                label=label,
                scenario=scenario,
            )
        )

    return normal_train_logs, test_windows
