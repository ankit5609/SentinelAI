export const scenarios = {
  normal: "Normal traffic",
  postgres_deadlock: "PostgreSQL deadlock",
  jvm_oom: "JVM memory exhaustion",
  redis_connection_refused: "Redis connection refused",
  kafka_consumer_lag: "Kafka consumer lag",
  k8s_crashloop: "Kubernetes restart loop",
  hdfs_block_corruption: "HDFS block corruption",
};

const examples = [
  [
    "postgres_deadlock",
    "payments-db",
    "Critical",
    "Two payment transactions locked the same rows in opposite order. Waiting requests exhausted the connection pool.",
    "ERROR PostgresExecutor: deadlock detected while waiting for ShareLock",
    "Inspect blocked transactions in pg_locks.",
    "Acquire rows in a consistent order and retry aborted transactions with backoff.",
    "postgres_deadlock",
  ],
  [
    "jvm_oom",
    "order-worker",
    "High",
    "The order worker exhausted its heap while processing a large batch.",
    "FATAL PodMonitor: OOMKilled exit_code=137",
    "Inspect the heap profile and garbage collection pauses.",
    "Reduce the batch size and monitor memory after redeployment.",
    "jvm_oom",
  ],
  [
    "redis_connection_refused",
    "session-cache",
    "Medium",
    "The session store refused new connections after failover.",
    "ERROR connect ECONNREFUSED cache:6379",
    "Check the primary endpoint and Redis health.",
    "Reconnect clients to the healthy primary.",
    "redis_connection",
  ],
  [
    "kafka_consumer_lag",
    "billing-events",
    "High",
    "Slow processing caused workers to miss the poll interval.",
    "ERROR CommitFailedException: group rebalanced",
    "Compare consumer offsets with the partition heads.",
    "Reduce the size of each poll and monitor lag.",
    "kafka_consumer_lag",
  ],
  [
    "k8s_crashloop",
    "gateway",
    "Medium",
    "A missing configuration value caused the container to exit on startup.",
    "ERROR Back-off restarting failed container",
    "Check the previous container logs for startup errors.",
    "Restore the missing configuration and verify readiness.",
    "k8s_crashloop",
  ],
  [
    "hdfs_block_corruption",
    "storage-node",
    "High",
    "A replica failed its checksum verification.",
    "ERROR ChecksumException: CRC mismatch",
    "Identify affected replicas with a filesystem check.",
    "Recover from a healthy replica and verify checksums.",
    "hdfs_block_corruption",
  ],
];
export const sample = Array.from({ length: 120 }, (_, i) => {
  const index = [115, 99, 88, 67, 51, 42, 24, 11].indexOf(i);
  const score =
    index < 0
      ? 0.12 +
        0.045 * Math.sin(i * 0.52) +
        0.04 * Math.cos(i * 0.23) +
        (0.095 * (Math.sin(i * 83) + 1)) / 2
      : [0.96, 0.82, 0.58, 0.77, 0.62, 0.87, 0.71, 0.65][index];
  const timestamp = new Date(2026, 9, 12, 13, 0, i * 30).toISOString();
  const row = {
    timestamp,
    window: {
      ensemble_score: +score.toFixed(3),
      is_anomaly: index >= 0,
      raw_logs: ["INFO Gateway: request completed status=200"],
    },
  };
  if (index < 0) return row;
  const [key, service, severity, root_cause, line, a, b, book] =
    examples[[0, 1, 2, 3, 4, 5, 3, 2][index]];
  const evidence_log_lines =
    index === 0
      ? [
          "WARN HikariPool: active=20/20 pending=18",
          line,
          "ERROR PaymentService: rolling back transaction",
        ]
      : [line];
  return {
    ...row,
    service,
    window: { ...row.window, raw_logs: evidence_log_lines },
    rca: {
      category: scenarios[key],
      severity,
      root_cause,
      evidence_log_lines,
      remediation_steps: [a, b],
      cited_runbooks: [book + "_runbook"],
    },
  };
});
export const incidents = sample.filter((x) => x.rca).reverse();
