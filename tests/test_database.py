import sqlite3
from datetime import datetime, timedelta, timezone

from btc_agent.database import SignalRepository
from btc_agent.models import AgentPrediction, Direction, Signal


def prediction(direction=Direction.UP):
    return AgentPrediction(
        probability_up=0.6 if direction == Direction.UP else 0.4,
        probability_down=0.4 if direction == Direction.UP else 0.6,
        direction=direction,
        confidence="MEDIUM",
        thesis="Enough text for a small test thesis.",
        supporting_evidence=["a", "b"],
    )


def test_settlement_and_metrics(tmp_path):
    repo = SignalRepository(tmp_path / "signals.db")
    now = datetime.now(timezone.utc)
    saved = repo.add(
        Signal(
            symbol="BTCUSDT",
            created_at=now - timedelta(minutes=11),
            expires_at=now - timedelta(minutes=1),
            entry_price=100,
            prediction=prediction(),
        )
    )
    assert len(repo.pending(now)) == 1
    settled = repo.settle(saved.id, 101)
    assert settled.is_correct is True
    assert round(settled.brier_score, 3) == 0.16
    metrics = repo.performance()
    assert metrics.settled_count == 1
    assert metrics.accuracy == 1.0
    assert metrics.baseline_accuracy == 1.0
    assert round(metrics.mean_log_loss, 3) == 0.511
    assert round(metrics.expected_calibration_error, 3) == 0.4
    assert metrics.predicted_up_ratio == 1.0
    buckets = repo.calibration()
    assert buckets[0].probability_range == "60-65%"
    assert buckets[0].accuracy == 1.0
    repo.close()


def test_legacy_database_is_migrated(tmp_path):
    path = tmp_path / "legacy.db"
    connection = sqlite3.connect(path)
    connection.execute(
        """CREATE TABLE signals (
            id INTEGER PRIMARY KEY AUTOINCREMENT, symbol TEXT NOT NULL,
            created_at TEXT NOT NULL, expires_at TEXT NOT NULL,
            entry_price REAL NOT NULL, prediction_json TEXT NOT NULL,
            exit_price REAL, actual_direction TEXT, is_correct INTEGER,
            brier_score REAL
        )"""
    )
    connection.close()

    repo = SignalRepository(path)
    columns = {row[1] for row in repo.connection.execute("PRAGMA table_info(signals)")}
    assert {"model_provider", "model_name", "strategy_version"} <= columns
    repo.close()


def test_candidate_audit_log(tmp_path):
    repo = SignalRepository(tmp_path / "candidate.db")
    candidate_id = repo.record_candidate(
        score=-0.72,
        direction="DOWN",
        features={"composite_score": -0.72},
        status="waiting_confirmation",
        note="连续确认 1/2",
    )
    repo.update_candidate(candidate_id, "rejected", probability=0.54, note="概率不足")
    item = repo.recent_candidates(1)[0]
    assert item["status"] == "rejected"
    assert item["model_probability"] == 0.54
    assert item["note"] == "概率不足"
    repo.close()
