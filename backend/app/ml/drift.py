"""Data and model drift monitoring using Population Stability Index (PSI) and OOV tracking."""
import math
import threading
from collections import Counter, deque
from typing import Any

import numpy as np


class DriftMonitor:
    """Thread-safe monitor for template distribution shift (PSI) and unseen log rates."""

    def __init__(
        self,
        baseline_counts: dict[str, int] | None = None,
        psi_threshold: float = 0.25,
        max_history: int = 500,
    ):
        self._lock = threading.Lock()
        self.psi_threshold = psi_threshold
        self.baseline_probs = self._normalize_counts(baseline_counts or {})
        self.recent_templates: deque[str] = deque(maxlen=max_history)
        self.recent_latencies_ms: deque[float] = deque(maxlen=max_history)
        self.total_logs = 0
        self.unseen_logs = 0
        self.total_windows = 0
        self.anomaly_windows = 0

    def set_baseline(self, baseline_counts: dict[str, int]) -> None:
        """Update the baseline training template distribution."""
        with self._lock:
            self.baseline_probs = self._normalize_counts(baseline_counts)

    def record_window(
        self,
        template_ids: list[str],
        unseen_count: int,
        is_anomaly: bool,
        latency_ms: float,
    ) -> None:
        """Record a scored log window into rolling telemetry buffers."""
        with self._lock:
            self.total_windows += 1
            if is_anomaly:
                self.anomaly_windows += 1
            self.total_logs += len(template_ids)
            self.unseen_logs += unseen_count
            self.recent_templates.extend(template_ids)
            self.recent_latencies_ms.append(latency_ms)

    def compute_psi(self) -> float:
        """
        Compute Population Stability Index (PSI) between baseline and recent template proportions.

        Interpretation:
        - PSI < 0.10: No significant shift
        - 0.10 <= PSI < 0.25: Moderate shift
        - PSI >= 0.25: Significant distribution drift (retraining recommended)
        """
        with self._lock:
            if not self.baseline_probs or not self.recent_templates:
                return 0.0

            recent_counts = Counter(self.recent_templates)
            recent_probs = self._normalize_counts(dict(recent_counts))

            all_keys = set(self.baseline_probs.keys()) | set(recent_probs.keys())
            eps = 1e-4
            psi = 0.0
            for key in all_keys:
                expected = max(self.baseline_probs.get(key, eps), eps)
                actual = max(recent_probs.get(key, eps), eps)
                psi += (actual - expected) * math.log(actual / expected)
            return round(float(psi), 4)

    def get_summary(self) -> dict[str, Any]:
        """Return structured drift and inference telemetry metrics."""
        psi = self.compute_psi()
        with self._lock:
            latencies = list(self.recent_latencies_ms)
            p50, p95 = np.percentile(latencies, [50, 95]) if latencies else (0.0, 0.0)
            unseen_rate = (
                round(self.unseen_logs / self.total_logs, 4) if self.total_logs > 0 else 0.0
            )
            anomaly_rate = (
                round(self.anomaly_windows / self.total_windows, 4)
                if self.total_windows > 0
                else 0.0
            )

        if psi >= self.psi_threshold or unseen_rate >= 0.30:
            status = "drift_detected"
        elif psi >= 0.10 or unseen_rate >= 0.15:
            status = "moderate_shift"
        else:
            status = "stable"

        return {
            "total_windows_scored": self.total_windows,
            "anomaly_windows_detected": self.anomaly_windows,
            "anomaly_rate": anomaly_rate,
            "total_logs_processed": self.total_logs,
            "unseen_template_rate": unseen_rate,
            "psi_score": psi,
            "psi_threshold": self.psi_threshold,
            "drift_status": status,
            "latency_ms": {
                "p50": round(float(p50), 2),
                "p95": round(float(p95), 2),
            },
        }

    @staticmethod
    def _normalize_counts(counts: dict[str, int]) -> dict[str, float]:
        total = sum(counts.values())
        if total <= 0:
            return {}
        return {k: v / total for k, v in counts.items()}
