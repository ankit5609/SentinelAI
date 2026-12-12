"""Unit and integration tests for log cleaning, Drain3 parsing, ML/DL models, and drift."""
from pathlib import Path

from app.ml.cleaner import LogCleaner
from app.ml.dataset import generate_benchmark_windows, generate_training_logs
from app.ml.drift import DriftMonitor
from app.ml.features import LogFeatureBuilder
from app.ml.parser import UNK_IDX, LogTemplateParser
from app.ml.pipeline import AnomalyPipeline


def test_log_cleaner_masks_dynamic_variables():
    cleaner = LogCleaner()
    raw = (
        "2026-12-12 10:15:32 ERROR dfs.DataNode: Receiving block blk_-1608999687919862906 "
        "from /10.24.1.12:50010 latency 452ms addr 0x7fa1"
    )
    cleaned = cleaner.clean(raw)

    assert cleaned.level == "ERROR"
    assert cleaned.session_id == "blk_-1608999687919862906"
    assert "<BLK>" in cleaned.normalized
    assert "<IP>" in cleaned.normalized
    assert "<DUR>" in cleaned.normalized
    assert "<HEX>" in cleaned.normalized
    assert "10.24.1.12" not in cleaned.normalized


def test_drain3_parser_frozen_vocabulary_detects_unseen():
    parser = LogTemplateParser()
    tid1, idx1, _ = parser.fit_line("INFO service.OrderController: Fetching order <UUID>")
    tid2, idx2, _ = parser.fit_line("INFO service.OrderController: Fetching order <UUID>")

    assert tid1 == tid2
    assert idx1 == idx2

    matched_id, matched_idx, _, unseen = parser.match_line(
        "INFO service.OrderController: Fetching order <UUID>"
    )
    assert not unseen
    assert matched_id == tid1
    assert matched_idx == idx1

    unk_id, unk_idx, _, is_unseen = parser.match_line(
        "FATAL kernel.Panic: Totally novel unseen crash signature <HEX>"
    )
    assert is_unseen
    assert unk_id == "E_UNK"
    assert unk_idx == UNK_IDX


def test_pipeline_trains_scores_persists_and_separates_anomalies(tmp_path: Path):
    pipeline = AnomalyPipeline(artifacts_dir=tmp_path)
    normal_logs = generate_training_logs(num_lines=400, seed=42)
    summary = pipeline.train_from_normal_logs(normal_logs, epochs=6)

    assert summary["total_windows"] > 0
    assert summary["vocab_size"] >= 5

    bench = generate_benchmark_windows(num_normal=10, num_anomaly=10, window_size=20, seed=7)
    normal_scores = []
    anomaly_scores = []

    for bw in bench:
        res = pipeline.score_raw_logs(bw.raw_logs, record_drift=True)[0]
        if bw.label == 0:
            normal_scores.append(res.ensemble_score)
        else:
            anomaly_scores.append(res.ensemble_score)

    assert sum(anomaly_scores) / len(anomaly_scores) > sum(normal_scores) / len(normal_scores)

    pipeline.save()
    reloaded = AnomalyPipeline(artifacts_dir=tmp_path)
    assert reloaded.load()
    assert reloaded.is_ready


def test_drift_monitor_detects_psi_shift():
    monitor = DriftMonitor(baseline_counts={"E1": 50, "E2": 50}, psi_threshold=0.25)

    for _ in range(10):
        monitor.record_window(
            template_ids=["E1", "E2"] * 5,
            unseen_count=0,
            is_anomaly=False,
            latency_ms=4.0,
        )
    assert monitor.get_summary()["drift_status"] == "stable"

    # Inject heavy shift towards unseen / rare templates
    for _ in range(30):
        monitor.record_window(
            template_ids=["E_UNK"] * 10,
            unseen_count=10,
            is_anomaly=True,
            latency_ms=12.0,
        )
    summary = monitor.get_summary()
    assert summary["psi_score"] > 0.25
    assert summary["drift_status"] == "drift_detected"


def test_feature_builder_session_and_sliding_windows():
    cleaner = LogCleaner()
    parser = LogTemplateParser()
    builder = LogFeatureBuilder(window_size=5, stride=2)

    lines = [
        "2026-12-12 10:00:01 INFO dfs.DataNode: Receiving block blk_111 src: /10.0.0.1:50010",
        "2026-12-12 10:00:02 INFO dfs.DataNode: Received block blk_111",
        "2026-12-12 10:00:03 INFO dfs.DataNode: Receiving block blk_222 src: /10.0.0.2:50010",
    ]
    events = []
    from app.ml.parser import ParsedLogEvent

    for item in cleaner.clean_batch(lines):
        tid, idx, ttext = parser.fit_line(item.normalized)
        events.append(
            ParsedLogEvent(
                template_id=tid,
                template_idx=idx,
                template_text=ttext,
                is_unseen=False,
                level=item.level,
                raw=item.raw,
                normalized=item.normalized,
                session_id=item.session_id,
            )
        )

    sessions = builder.build_session_windows(events)
    assert len(sessions) == 2
    seq = builder.to_sequence_matrix(sessions)
    assert seq.shape == (2, 5)


def test_load_bgl_split_strips_labels_chronologically(tmp_path: Path):
    from app.ml.dataset import load_bgl_split

    bgl_file = tmp_path / "BGL.log"
    lines = [
        "- 1117838570 2005.06.03 R02-M1-N0-C:J12-U11 2005-06-03-15.42.50.363779 R02-M1-N0-C:J12-U11 RAS KERNEL INFO instruction cache parity error corrected",
        "KERNDTLB 1117842897 2005.06.03 R04-M0-N4-C:J12-U11 2005-06-03-16.54.57.094162 R04-M0-N4-C:J12-U11 RAS KERNEL FATAL data TLB error interrupt",
        "- 1117838571 2005.06.03 R02-M1-N0-C:J12-U11 2005-06-03-15.42.51.363779 R02-M1-N0-C:J12-U11 RAS KERNEL INFO instruction cache parity error corrected",
        "APPREAD 1117869872 2005.06.04 R23-M1-N8-I:J18-U11 2005-06-04-00.24.32.398284 R23-M1-N8-I:J18-U11 RAS APP FATAL ciod: failed to read message prefix",
    ]
    bgl_file.write_text("\n".join(lines), encoding="utf-8")

    train_logs, test_wins = load_bgl_split(
        bgl_path=bgl_file, train_lines=2, test_lines=2, window_size=2, stride=2
    )
    assert len(train_logs) == 1
    assert not train_logs[0].startswith("-")
    assert len(test_wins) == 1
    assert test_wins[0].label == 1
    assert test_wins[0].scenario == "APPREAD"
    assert not any(line.startswith("APPREAD") for line in test_wins[0].raw_logs)


def test_latency_percentiles_for_small_samples():
    from app.ml.drift import DriftMonitor

    monitor = DriftMonitor()
    assert monitor.get_summary()["latency_ms"] == {"p50": 0, "p95": 0}
    monitor.record_window(["E1"], 0, False, 10)
    assert monitor.get_summary()["latency_ms"] == {"p50": 10, "p95": 10}
    monitor.record_window(["E1"], 0, False, 110)
    assert monitor.get_summary()["latency_ms"] == {"p50": 60, "p95": 105}
