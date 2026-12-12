"""Unified ML/DL anomaly detection pipeline orchestrator for SentinelAI."""
import json
import pickle
import time
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.core.config import settings
from app.core.logger import logger
from app.ml.cleaner import LogCleaner
from app.ml.drift import DriftMonitor
from app.ml.features import LogFeatureBuilder, LogWindow
from app.ml.isolation_model import IsolationForestDetector
from app.ml.lstm_autoencoder import LSTMAnomalyDetector
from app.ml.parser import LogTemplateParser, ParsedLogEvent


@dataclass(slots=True)
class WindowScoringResult:
    """Combined anomaly prediction from both ML and DL detectors for a single window."""

    window_id: str
    is_anomaly: bool
    ensemble_score: float
    iso_score: float
    iso_anomaly: bool
    lstm_loss: float
    lstm_score: float
    lstm_anomaly: bool
    lstm_threshold: float
    error_ratio: float
    unk_ratio: float
    template_ids: list[str]
    raw_logs: list[str]
    latency_ms: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "window_id": self.window_id,
            "is_anomaly": self.is_anomaly,
            "ensemble_score": round(self.ensemble_score, 4),
            "isolation_forest": {
                "score": round(self.iso_score, 4),
                "is_anomaly": self.iso_anomaly,
            },
            "lstm_autoencoder": {
                "reconstruction_loss": round(self.lstm_loss, 4),
                "threshold": round(self.lstm_threshold, 4),
                "score": round(self.lstm_score, 4),
                "is_anomaly": self.lstm_anomaly,
            },
            "stats": {
                "error_ratio": round(self.error_ratio, 4),
                "unseen_template_ratio": round(self.unk_ratio, 4),
                "window_length": len(self.raw_logs),
            },
            "template_ids": self.template_ids,
            "raw_logs": self.raw_logs,
            "latency_ms": round(self.latency_ms, 2),
        }


class AnomalyPipeline:
    """End-to-end log normalization, Drain3 parsing, dual ML/DL scoring, and drift tracking."""

    def __init__(self, artifacts_dir: Path | None = None):
        self.artifacts_dir = artifacts_dir or settings.ARTIFACTS_DIR
        self.cleaner = LogCleaner()
        self.parser = LogTemplateParser()
        self.feature_builder = LogFeatureBuilder(
            window_size=settings.WINDOW_SIZE,
            stride=settings.WINDOW_STRIDE,
        )
        self.iso_detector: IsolationForestDetector | None = None
        self.lstm_detector: LSTMAnomalyDetector | None = None
        self.drift_monitor = DriftMonitor(psi_threshold=settings.PSI_DRIFT_THRESHOLD)
        self.is_ready = False

    def parse_raw_logs(self, raw_logs: list[str], fit_parser: bool = False) -> list[ParsedLogEvent]:
        """Clean and parse raw log lines into structured template events."""
        cleaned = self.cleaner.clean_batch(raw_logs)
        events: list[ParsedLogEvent] = []
        for item in cleaned:
            if fit_parser:
                tid, idx, ttext = self.parser.fit_line(item.normalized)
                unseen = False
            else:
                tid, idx, ttext, unseen = self.parser.match_line(item.normalized)

            events.append(
                ParsedLogEvent(
                    template_id=tid,
                    template_idx=idx,
                    template_text=ttext,
                    is_unseen=unseen,
                    level=item.level,
                    raw=item.raw,
                    normalized=item.normalized,
                    session_id=item.session_id,
                )
            )
        return events

    def train_from_normal_logs(
        self,
        normal_logs: list[str],
        use_session_windows: bool = False,
        epochs: int | None = None,
    ) -> dict[str, Any]:
        """Train Drain3 vocabulary, Isolation Forest, and PyTorch LSTM Autoencoder on normal logs."""
        events = self.parse_raw_logs(normal_logs, fit_parser=True)
        windows = (
            self.feature_builder.build_session_windows(events)
            if use_session_windows
            else self.feature_builder.build_sliding_windows(events, prefix="train")
        )
        if not windows:
            raise ValueError("No log windows produced from training data.")

        # 1. Fit Isolation Forest on TF-IDF + engineered window features
        tabular_x = self.feature_builder.fit_transform_tabular(windows)
        self.iso_detector = IsolationForestDetector(
            contamination=settings.ISOLATION_CONTAMINATION
        ).fit(tabular_x)

        # 2. Fit PyTorch LSTM Autoencoder on discrete template sequences
        seq_x = self.feature_builder.to_sequence_matrix(windows)
        self.lstm_detector = LSTMAnomalyDetector(
            vocab_size=self.parser.vocab_size,
            embed_dim=settings.LSTM_EMBED_DIM,
            hidden_dim=settings.LSTM_HIDDEN_DIM,
            num_layers=settings.LSTM_NUM_LAYERS,
            sigma_threshold=settings.ANOMALY_SIGMA_THRESHOLD,
        )
        history = self.lstm_detector.fit(
            seq_x,
            epochs=epochs or settings.LSTM_EPOCHS,
            batch_size=settings.LSTM_BATCH_SIZE,
            lr=settings.LSTM_LEARNING_RATE,
        )

        # 3. Record baseline template distribution for PSI drift monitoring
        baseline_counts = Counter(e.template_id for e in events)
        self.drift_monitor.set_baseline(dict(baseline_counts))
        self.is_ready = True

        summary = {
            "total_logs_trained": len(events),
            "total_windows": len(windows),
            "vocab_size": self.parser.vocab_size,
            "lstm_final_loss": round(history["train_loss"][-1], 4),
            "lstm_threshold": round(self.lstm_detector.threshold, 4),
        }
        logger.info(f"Training completed: {summary}")
        return summary

    def score_windows(self, windows: list[LogWindow], record_drift: bool = True) -> list[WindowScoringResult]:
        """Score pre-built LogWindow objects with both ML and DL models."""
        if not self.is_ready or self.iso_detector is None or self.lstm_detector is None:
            raise RuntimeError("AnomalyPipeline is not trained or loaded.")
        if not windows:
            return []

        start = time.perf_counter()
        tabular_x = self.feature_builder.transform_tabular(windows)
        seq_x = self.feature_builder.to_sequence_matrix(windows)

        iso_preds = self.iso_detector.predict(tabular_x)
        lstm_preds = self.lstm_detector.predict(seq_x)
        total_ms = (time.perf_counter() - start) * 1000.0
        per_window_ms = total_ms / max(len(windows), 1)

        results: list[WindowScoringResult] = []
        for win, iso_p, lstm_p in zip(windows, iso_preds, lstm_preds):
            # Calibrated ensemble: weight sequence DL higher + boost if error/unseen spikes
            ensemble_score = (0.6 * lstm_p.normalized_score) + (0.4 * iso_p.anomaly_score)
            is_anomaly = bool(
                lstm_p.is_anomaly
                or (iso_p.is_anomaly and ensemble_score >= 0.55)
                or win.error_ratio >= 0.25
            )

            if record_drift:
                unseen_count = sum(1 for e in win.events if e.is_unseen)
                self.drift_monitor.record_window(
                    template_ids=win.template_ids,
                    unseen_count=unseen_count,
                    is_anomaly=is_anomaly,
                    latency_ms=per_window_ms,
                )

            results.append(
                WindowScoringResult(
                    window_id=win.window_id,
                    is_anomaly=is_anomaly,
                    ensemble_score=float(ensemble_score),
                    iso_score=iso_p.anomaly_score,
                    iso_anomaly=iso_p.is_anomaly,
                    lstm_loss=lstm_p.reconstruction_loss,
                    lstm_score=lstm_p.normalized_score,
                    lstm_anomaly=lstm_p.is_anomaly,
                    lstm_threshold=self.lstm_detector.threshold,
                    error_ratio=win.error_ratio,
                    unk_ratio=win.unk_ratio,
                    template_ids=win.template_ids,
                    raw_logs=[e.raw for e in win.events],
                    latency_ms=per_window_ms,
                )
            )
        return results

    def score_raw_logs(
        self, raw_logs: list[str], use_session_windows: bool = False, record_drift: bool = True
    ) -> list[WindowScoringResult]:
        """Parse and score a batch of raw log lines end-to-end."""
        events = self.parse_raw_logs(raw_logs, fit_parser=False)
        windows = (
            self.feature_builder.build_session_windows(events)
            if use_session_windows
            else self.feature_builder.build_sliding_windows(events, prefix="infer")
        )
        return self.score_windows(windows, record_drift=record_drift)

    def save(self) -> None:
        """Persist all pipeline artifacts to artifacts_dir."""
        if not self.is_ready or self.iso_detector is None or self.lstm_detector is None:
            raise RuntimeError("Cannot save an untrained AnomalyPipeline.")

        self.artifacts_dir.mkdir(parents=True, exist_ok=True)
        self.parser.save(self.artifacts_dir / "parser.pkl")
        with open(self.artifacts_dir / "features.pkl", "wb") as f:
            pickle.dump(self.feature_builder, f)
        self.iso_detector.save(self.artifacts_dir / "iso_forest.pkl")
        self.lstm_detector.save(self.artifacts_dir / "lstm_ae.pt")
        with open(self.artifacts_dir / "baseline_counts.json", "w", encoding="utf-8") as f:
            json.dump(self.drift_monitor.baseline_probs, f, indent=2)
        logger.info(f"Saved SentinelAI pipeline artifacts to {self.artifacts_dir}")

    def load(self) -> bool:
        """Load persisted pipeline artifacts from artifacts_dir."""
        required = [
            self.artifacts_dir / "parser.pkl",
            self.artifacts_dir / "features.pkl",
            self.artifacts_dir / "iso_forest.pkl",
            self.artifacts_dir / "lstm_ae.pt",
        ]
        if not all(p.exists() for p in required):
            return False

        self.parser = LogTemplateParser.load(self.artifacts_dir / "parser.pkl")
        with open(self.artifacts_dir / "features.pkl", "rb") as f:
            self.feature_builder = pickle.load(f)
        self.iso_detector = IsolationForestDetector.load(self.artifacts_dir / "iso_forest.pkl")
        self.lstm_detector = LSTMAnomalyDetector.load(self.artifacts_dir / "lstm_ae.pt")

        baseline_path = self.artifacts_dir / "baseline_counts.json"
        if baseline_path.exists():
            with open(baseline_path, "r", encoding="utf-8") as f:
                probs = json.load(f)
            with self.drift_monitor._lock:
                self.drift_monitor.baseline_probs = probs

        self.is_ready = True
        logger.info(f"Loaded SentinelAI pipeline artifacts from {self.artifacts_dir}")
        return True
