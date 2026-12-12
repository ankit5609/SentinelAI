"""Windowing and dual feature extraction (TF-IDF + sequence tensors) for SentinelAI."""
from collections import defaultdict
from dataclasses import dataclass

import numpy as np
from scipy.sparse import csr_matrix, hstack
from sklearn.feature_extraction.text import TfidfVectorizer

from app.ml.parser import PAD_IDX, ParsedLogEvent


@dataclass(slots=True)
class LogWindow:
    """A grouped sequence of parsed log events ready for ML/DL scoring."""

    window_id: str
    events: list[ParsedLogEvent]
    template_ids: list[str]
    sequence_indices: list[int]
    error_ratio: float
    warn_ratio: float
    unk_ratio: float
    unique_ratio: float


class LogFeatureBuilder:
    """Build sequence tensors for PyTorch LSTM and TF-IDF + stats matrices for Isolation Forest."""

    def __init__(self, window_size: int = 20, stride: int = 5):
        self.window_size = window_size
        self.stride = stride
        self.tfidf = TfidfVectorizer(
            token_pattern=r"\S+",
            lowercase=False,
            sublinear_tf=True,
        )
        self.is_fitted = False

    def build_sliding_windows(
        self, events: list[ParsedLogEvent], prefix: str = "win"
    ) -> list[LogWindow]:
        """Slice an ordered stream of parsed log events into fixed-stride windows."""
        if not events:
            return []

        if len(events) <= self.window_size:
            return [self._to_window(f"{prefix}_0", events)]

        windows: list[LogWindow] = []
        for idx, start in enumerate(range(0, len(events) - self.window_size + 1, self.stride)):
            chunk = events[start : start + self.window_size]
            windows.append(self._to_window(f"{prefix}_{idx}", chunk))

        # Ensure trailing logs are not silently dropped when stream is not aligned to stride
        last_start = (len(events) - self.window_size)
        if last_start % self.stride != 0:
            chunk = events[-self.window_size :]
            windows.append(self._to_window(f"{prefix}_{len(windows)}", chunk))

        return windows

    def build_session_windows(self, events: list[ParsedLogEvent]) -> list[LogWindow]:
        """Group logs by session_id (e.g. HDFS block ID), falling back to sliding windows."""
        grouped: dict[str, list[ParsedLogEvent]] = defaultdict(list)
        unscoped: list[ParsedLogEvent] = []

        for event in events:
            if event.session_id:
                grouped[event.session_id].append(event)
            else:
                unscoped.append(event)

        windows = [
            self._to_window(session_id, session_events)
            for session_id, session_events in grouped.items()
        ]
        if unscoped:
            windows.extend(self.build_sliding_windows(unscoped, prefix="stream"))
        return windows

    def fit_transform_tabular(self, windows: list[LogWindow]) -> csr_matrix:
        """Fit TF-IDF over template sequences and concatenate engineered window statistics."""
        corpus = [" ".join(w.template_ids) for w in windows]
        tfidf_mat = self.tfidf.fit_transform(corpus)
        self.is_fitted = True
        stats_mat = self._stats_matrix(windows)
        return hstack([tfidf_mat, stats_mat], format="csr")

    def transform_tabular(self, windows: list[LogWindow]) -> csr_matrix:
        """Transform windows into TF-IDF + engineered statistics matrix."""
        if not self.is_fitted:
            raise RuntimeError("LogFeatureBuilder TF-IDF vectorizer must be fitted first.")
        corpus = [" ".join(w.template_ids) for w in windows]
        tfidf_mat = self.tfidf.transform(corpus)
        stats_mat = self._stats_matrix(windows)
        return hstack([tfidf_mat, stats_mat], format="csr")

    def to_sequence_matrix(self, windows: list[LogWindow]) -> np.ndarray:
        """Convert windows into fixed-shape (N, window_size) integer arrays for PyTorch."""
        arr = np.full((len(windows), self.window_size), PAD_IDX, dtype=np.int64)
        for row_idx, win in enumerate(windows):
            seq = win.sequence_indices[: self.window_size]
            arr[row_idx, : len(seq)] = seq
        return arr

    def _to_window(self, window_id: str, events: list[ParsedLogEvent]) -> LogWindow:
        n = max(len(events), 1)
        template_ids = [e.template_id for e in events]
        seq_indices = [e.template_idx for e in events]
        error_count = sum(1 for e in events if e.level in {"ERROR", "FATAL"})
        warn_count = sum(1 for e in events if e.level == "WARN")
        unk_count = sum(1 for e in events if e.is_unseen)
        unique_count = len(set(template_ids))

        return LogWindow(
            window_id=window_id,
            events=events,
            template_ids=template_ids,
            sequence_indices=seq_indices,
            error_ratio=error_count / n,
            warn_ratio=warn_count / n,
            unk_ratio=unk_count / n,
            unique_ratio=unique_count / n,
        )

    @staticmethod
    def _stats_matrix(windows: list[LogWindow]) -> csr_matrix:
        stats = np.array(
            [
                [w.error_ratio, w.warn_ratio, w.unk_ratio, w.unique_ratio]
                for w in windows
            ],
            dtype=np.float64,
        )
        return csr_matrix(stats)
