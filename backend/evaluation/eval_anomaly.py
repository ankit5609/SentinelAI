"""Train SentinelAI models and benchmark Isolation Forest vs PyTorch LSTM Autoencoder on real BGL logs."""

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np
import torch
from sklearn.metrics import (
    average_precision_score,
    confusion_matrix,
    f1_score,
    precision_recall_curve,
    precision_score,
    recall_score,
    roc_auc_score,
)

BACKEND_ROOT = Path(__file__).resolve().parent.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.core.config import settings
from app.core.logger import logger
from app.ml.dataset import (
    generate_benchmark_windows,
    generate_training_logs,
    load_bgl_split,
)
from app.ml.pipeline import AnomalyPipeline


def _compute_metrics(
    y_true: np.ndarray, y_pred: np.ndarray, y_score: np.ndarray, latency_ms: float
) -> dict:
    return {
        "tn_fp_fn_tp": confusion_matrix(y_true, y_pred, labels=[0, 1]).ravel().tolist(),
        "precision": round(float(precision_score(y_true, y_pred, zero_division=0)), 4),
        "recall": round(float(recall_score(y_true, y_pred, zero_division=0)), 4),
        "f1_score": round(float(f1_score(y_true, y_pred, zero_division=0)), 4),
        "roc_auc": round(float(roc_auc_score(y_true, y_score)), 4),
        "pr_auc": round(float(average_precision_score(y_true, y_score)), 4),
        "avg_latency_ms_per_window": round(latency_ms, 3),
    }


def run_evaluation(
    save_artifacts: bool = True,
    use_real_bgl: bool = True,
    train_lines: int = 100000,
    test_lines: int = 200000,
    epochs: int = 10,
) -> dict:
    """Train on normal baseline logs and evaluate all models on labeled benchmark windows."""
    settings.ensure_directories()
    torch.manual_seed(42)
    np.random.seed(42)
    pipeline = AnomalyPipeline()
    audit = {}

    bgl_path = settings.DATA_DIR / "raw" / "BGL.log"
    if use_real_bgl:
        dataset_name = "LogHub Blue Gene/L (BGL)"
        logger.info(
            f"Loading real {dataset_name} split (train={train_lines}, test={test_lines})..."
        )
        normal_logs, benchmark = load_bgl_split(
            bgl_path=bgl_path,
            train_lines=train_lines,
            test_lines=200000 + test_lines,
            window_size=settings.WINDOW_SIZE,
            stride=settings.WINDOW_SIZE,
        )
        # Non-overlapping training stride keeps training fast on 100k+ real log lines
        pipeline.feature_builder.stride = settings.WINDOW_SIZE
        # Use larger batch size for 100k+ real logs
        settings.LSTM_BATCH_SIZE = 128
    else:
        dataset_name = "Synthetic Microservice + HDFS Benchmark"
        normal_logs = generate_training_logs(num_lines=3000, seed=42)
        benchmark = generate_benchmark_windows(
            num_normal=120, num_anomaly=40, window_size=settings.WINDOW_SIZE
        )

    train_summary = pipeline.train_from_normal_logs(normal_logs, epochs=epochs)

    def parse(bw):
        events = pipeline.parse_raw_logs(bw.raw_logs, fit_parser=False)
        return pipeline.feature_builder._to_window(bw.window_id, events)

    if use_real_bgl:
        n = 200000 // settings.WINDOW_SIZE
        if (
            200000 % settings.WINDOW_SIZE
            or len(benchmark) != n + test_lines // settings.WINDOW_SIZE
        ):
            raise ValueError("Expected complete validation and test partitions")
        validation, benchmark = benchmark[:n], benchmark[n:]
        labels = np.array([w.label for w in validation])
        val = [parse(w) for w in validation]
        detector = pipeline.iso_detector
        scores = detector.score_samples(pipeline.feature_builder.transform_tabular(val))
        precision, recall, thresholds = precision_recall_curve(labels, scores)
        f1 = 2 * precision * recall / np.maximum(precision + recall, 1e-12)
        original = detector.threshold
        detector.threshold = float(np.nextafter(thresholds[np.argmax(f1[:-1])], -np.inf))
        audit = {
            "train_lines": train_lines,
            "validation_lines": 200000,
            "test_lines": test_lines,
            "validation_positives": int(labels.sum()),
            "original_threshold": original,
            "calibrated_threshold": detector.threshold,
            "validation_f1_before": float(f1_score(labels, scores > original)),
            "validation_f1_after": float(f1_score(labels, scores > detector.threshold)),
        }
    y_true = np.array([w.label for w in benchmark], dtype=int)
    parsed_windows = [parse(w) for w in benchmark]
    if audit:
        known = {tuple(w.raw_logs) for w in validation}
        audit["exact_validation_duplicates_in_test"] = sum(
            tuple(w.raw_logs) in known for w in benchmark
        )
        audit["unique_test_sequences"] = len({tuple(w.template_ids) for w in parsed_windows})

    # Time Isolation Forest individually
    t0 = time.perf_counter()
    tab_x = pipeline.feature_builder.transform_tabular(parsed_windows)
    iso_preds = pipeline.iso_detector.predict(tab_x)
    iso_ms = ((time.perf_counter() - t0) * 1000.0) / len(parsed_windows)

    # Time PyTorch LSTM Autoencoder individually
    t1 = time.perf_counter()
    seq_x = pipeline.feature_builder.to_sequence_matrix(parsed_windows)
    lstm_preds = pipeline.lstm_detector.predict(seq_x)
    lstm_ms = ((time.perf_counter() - t1) * 1000.0) / len(parsed_windows)

    # Combined Ensemble
    t2 = time.perf_counter()
    ensemble_results = pipeline.score_windows(parsed_windows, record_drift=False)
    ens_ms = ((time.perf_counter() - t2) * 1000.0) / len(parsed_windows)

    report = {
        "audit": audit,
        "dataset": {
            "name": dataset_name,
            "total_windows": len(benchmark),
            "normal_windows": int((y_true == 0).sum()),
            "anomaly_windows": int((y_true == 1).sum()),
        },
        "training_summary": train_summary,
        "models": {
            "isolation_forest": _compute_metrics(
                y_true,
                np.array([int(p.is_anomaly) for p in iso_preds]),
                np.array([p.anomaly_score for p in iso_preds]),
                iso_ms,
            ),
            "lstm_autoencoder": _compute_metrics(
                y_true,
                np.array([int(p.is_anomaly) for p in lstm_preds]),
                np.array([p.normalized_score for p in lstm_preds]),
                lstm_ms,
            ),
            "hybrid_ensemble": _compute_metrics(
                y_true,
                np.array([int(r.is_anomaly) for r in ensemble_results]),
                np.array([r.ensemble_score for r in ensemble_results]),
                ens_ms,
            ),
        },
    }

    if audit:
        iso = np.array([p.anomaly_score for p in iso_preds])
        report["original_forest"] = _compute_metrics(y_true, iso > original, iso, iso_ms)
    if save_artifacts:
        pipeline.save()
        report_path = settings.ARTIFACTS_DIR / "eval_anomaly_report.json"
        report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Train and benchmark SentinelAI anomaly models")
    parser.add_argument(
        "--synthetic", action="store_true", help="Force synthetic dataset instead of real BGL"
    )
    parser.add_argument("--train-lines", type=int, default=100000)
    parser.add_argument("--test-lines", type=int, default=200000)
    parser.add_argument("--epochs", type=int, default=10)
    args = parser.parse_args()

    result = run_evaluation(
        save_artifacts=True,
        use_real_bgl=not args.synthetic,
        train_lines=args.train_lines,
        test_lines=args.test_lines,
        epochs=args.epochs,
    )
    print(json.dumps(result, indent=2))
