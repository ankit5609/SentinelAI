"""Classical ML anomaly detection using Scikit-Learn Isolation Forest."""
import pickle
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from scipy.sparse import csr_matrix
from sklearn.ensemble import IsolationForest


@dataclass(slots=True)
class IsolationPrediction:
    """Single-window prediction from Isolation Forest."""

    is_anomaly: bool
    anomaly_score: float


class IsolationForestDetector:
    """Isolation Forest detector operating on TF-IDF + window statistical features."""

    def __init__(self, contamination: float = 0.05, n_estimators: int = 200, random_state: int = 42):
        self.contamination = contamination
        self.n_estimators = n_estimators
        self.random_state = random_state
        self.model = IsolationForest(
            n_estimators=n_estimators,
            contamination=contamination,
            max_features=0.8,
            random_state=random_state,
            n_jobs=-1,
        )
        self.threshold: float = 0.5
        self.is_trained = False

    def fit(self, features: csr_matrix) -> "IsolationForestDetector":
        """Fit Isolation Forest on normal/majority training window features."""
        self.model.fit(features)
        self.is_trained = True
        train_scores = self.score_samples(features)
        # Calibrate decision threshold at the 95th percentile of normal training scores
        self.threshold = float(np.percentile(train_scores, 95))
        return self

    def score_samples(self, features: csr_matrix) -> np.ndarray:
        """
        Return anomaly scores in (0, 1) where higher values indicate stronger anomalies.
        """
        if not self.is_trained:
            raise RuntimeError("IsolationForestDetector is not trained.")
        raw_scores = -self.model.decision_function(features)
        return 1.0 / (1.0 + np.exp(-8.0 * raw_scores))

    def predict(self, features: csr_matrix) -> list[IsolationPrediction]:
        """Predict anomalies and calibrated scores for each feature row."""
        if not self.is_trained:
            raise RuntimeError("IsolationForestDetector is not trained.")
        scores = self.score_samples(features)
        return [
            IsolationPrediction(
                is_anomaly=bool(score > self.threshold),
                anomaly_score=float(score),
            )
            for score in scores
        ]

    def save(self, path: Path) -> None:
        """Persist trained Isolation Forest detector."""
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "wb") as f:
            pickle.dump(
                {
                    "model": self.model,
                    "contamination": self.contamination,
                    "n_estimators": self.n_estimators,
                    "random_state": self.random_state,
                    "threshold": self.threshold,
                    "is_trained": self.is_trained,
                },
                f,
            )

    @classmethod
    def load(cls, path: Path) -> "IsolationForestDetector":
        """Load trained Isolation Forest detector from disk."""
        with open(path, "rb") as f:
            data = pickle.load(f)
        instance = cls(
            contamination=data["contamination"],
            n_estimators=data["n_estimators"],
            random_state=data["random_state"],
        )
        instance.model = data["model"]
        instance.threshold = float(data.get("threshold", 0.5))
        instance.is_trained = data["is_trained"]
        return instance
