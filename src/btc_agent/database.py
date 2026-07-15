from __future__ import annotations

import json
import math
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from .models import AgentPrediction, CalibrationBucket, Direction, Performance, Signal


class SignalRepository:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.connection = sqlite3.connect(path)
        self.connection.row_factory = sqlite3.Row
        self.connection.execute("PRAGMA journal_mode=WAL")
        self.connection.execute(
            """
            CREATE TABLE IF NOT EXISTS signals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                symbol TEXT NOT NULL,
                created_at TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                entry_price REAL NOT NULL,
                prediction_json TEXT NOT NULL,
                model_provider TEXT,
                model_name TEXT,
                strategy_version TEXT,
                exit_price REAL,
                actual_direction TEXT,
                is_correct INTEGER,
                brier_score REAL
            )
            """
        )
        self._ensure_column("model_provider", "TEXT")
        self._ensure_column("model_name", "TEXT")
        self._ensure_column("strategy_version", "TEXT")
        self.connection.execute(
            """CREATE TABLE IF NOT EXISTS candidate_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT NOT NULL,
                score REAL NOT NULL,
                direction TEXT NOT NULL,
                features_json TEXT NOT NULL,
                status TEXT NOT NULL,
                model_probability REAL,
                signal_id INTEGER,
                note TEXT
            )"""
        )
        self.connection.commit()

    def _ensure_column(self, name: str, sql_type: str) -> None:
        columns = {row[1] for row in self.connection.execute("PRAGMA table_info(signals)")}
        if name not in columns:
            self.connection.execute(f"ALTER TABLE signals ADD COLUMN {name} {sql_type}")

    def close(self) -> None:
        self.connection.close()

    def add(self, signal: Signal) -> Signal:
        cursor = self.connection.execute(
            """INSERT INTO signals(
                   symbol, created_at, expires_at, entry_price, prediction_json,
                   model_provider, model_name, strategy_version
               ) VALUES(?,?,?,?,?,?,?,?)""",
            (
                signal.symbol,
                signal.created_at.isoformat(),
                signal.expires_at.isoformat(),
                signal.entry_price,
                signal.prediction.model_dump_json(),
                signal.model_provider,
                signal.model_name,
                signal.strategy_version,
            ),
        )
        self.connection.commit()
        signal.id = int(cursor.lastrowid)
        return signal

    def pending(self, now: datetime | None = None) -> list[Signal]:
        now = now or datetime.now(timezone.utc)
        rows = self.connection.execute(
            "SELECT * FROM signals WHERE exit_price IS NULL AND expires_at <= ? ORDER BY expires_at",
            (now.isoformat(),),
        ).fetchall()
        return [self._from_row(row) for row in rows]

    def settle(self, signal_id: int, exit_price: float) -> Signal:
        row = self.connection.execute("SELECT * FROM signals WHERE id = ?", (signal_id,)).fetchone()
        if row is None:
            raise KeyError(signal_id)
        signal = self._from_row(row)
        # A tie is conservatively counted as DOWN for the binary outcome.
        actual = Direction.UP if exit_price > signal.entry_price else Direction.DOWN
        correct = actual == signal.prediction.direction
        outcome_up = 1.0 if actual == Direction.UP else 0.0
        brier = (signal.prediction.probability_up - outcome_up) ** 2
        self.connection.execute(
            "UPDATE signals SET exit_price=?, actual_direction=?, is_correct=?, brier_score=? WHERE id=?",
            (exit_price, actual.value, int(correct), brier, signal_id),
        )
        self.connection.commit()
        signal.exit_price = exit_price
        signal.actual_direction = actual
        signal.is_correct = correct
        signal.brier_score = brier
        return signal

    def recent(self, limit: int = 20) -> list[Signal]:
        rows = self.connection.execute("SELECT * FROM signals ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [self._from_row(row) for row in rows]

    def active_count(self) -> int:
        row = self.connection.execute(
            "SELECT COUNT(*) count FROM signals WHERE exit_price IS NULL"
        ).fetchone()
        return int(row["count"] or 0)

    def latest_signal_time(self) -> datetime | None:
        row = self.connection.execute(
            "SELECT created_at FROM signals ORDER BY created_at DESC LIMIT 1"
        ).fetchone()
        return datetime.fromisoformat(row["created_at"]) if row else None

    def record_candidate(
        self,
        score: float,
        direction: str,
        features: dict[str, object],
        status: str,
        note: str | None = None,
    ) -> int:
        cursor = self.connection.execute(
            """INSERT INTO candidate_events(
                   created_at, score, direction, features_json, status, note
               ) VALUES(?,?,?,?,?,?)""",
            (
                datetime.now(timezone.utc).isoformat(),
                score,
                direction,
                json.dumps(features, ensure_ascii=False),
                status,
                note,
            ),
        )
        self.connection.commit()
        return int(cursor.lastrowid)

    def update_candidate(
        self,
        candidate_id: int,
        status: str,
        probability: float | None = None,
        signal_id: int | None = None,
        note: str | None = None,
    ) -> None:
        self.connection.execute(
            """UPDATE candidate_events
               SET status=?, model_probability=?, signal_id=?, note=? WHERE id=?""",
            (status, probability, signal_id, note, candidate_id),
        )
        self.connection.commit()

    def recent_candidates(self, limit: int = 20) -> list[dict[str, object]]:
        rows = self.connection.execute(
            "SELECT * FROM candidate_events ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
        return [
            {
                "id": row["id"],
                "created_at": row["created_at"],
                "score": row["score"],
                "direction": row["direction"],
                "status": row["status"],
                "model_probability": row["model_probability"],
                "signal_id": row["signal_id"],
                "note": row["note"],
            }
            for row in rows
        ]

    def performance(self) -> Performance:
        row = self.connection.execute(
            """SELECT COUNT(*) count, AVG(is_correct) accuracy, AVG(brier_score) brier,
                      SUM(CASE WHEN actual_direction='UP' THEN 1 ELSE 0 END) up_count,
                      SUM(CASE WHEN actual_direction='DOWN' THEN 1 ELSE 0 END) down_count
               FROM signals WHERE exit_price IS NOT NULL"""
        ).fetchone()
        count = int(row["count"] or 0)
        up_count = int(row["up_count"] or 0)
        down_count = int(row["down_count"] or 0)
        detail_rows = self.connection.execute(
            """SELECT prediction_json, actual_direction
               FROM signals WHERE exit_price IS NOT NULL"""
        ).fetchall()
        log_losses: list[float] = []
        predicted_up = 0
        for detail in detail_rows:
            prediction = AgentPrediction.model_validate(json.loads(detail["prediction_json"]))
            outcome_up = detail["actual_direction"] == Direction.UP.value
            probability = prediction.probability_up if outcome_up else prediction.probability_down
            log_losses.append(-math.log(min(max(probability, 1e-9), 1 - 1e-9)))
            predicted_up += prediction.direction == Direction.UP
        calibration = self.calibration()
        ece = (
            sum(
                bucket.count / count * abs(bucket.mean_confidence - bucket.accuracy)
                for bucket in calibration
            )
            if count else None
        )
        return Performance(
            settled_count=count,
            accuracy=float(row["accuracy"]) if row["accuracy"] is not None else None,
            mean_brier_score=float(row["brier"]) if row["brier"] is not None else None,
            up_count=up_count,
            down_count=down_count,
            baseline_accuracy=max(up_count, down_count) / count if count else None,
            mean_log_loss=sum(log_losses) / len(log_losses) if log_losses else None,
            expected_calibration_error=ece,
            predicted_up_ratio=predicted_up / count if count else None,
        )

    def calibration(self) -> list[CalibrationBucket]:
        """Bucket settled signals by the predicted direction's stated probability."""
        buckets: dict[str, list[tuple[float, bool]]] = {
            "50-55%": [], "55-60%": [], "60-65%": [], "65-70%": [], "70-100%": []
        }
        rows = self.connection.execute(
            "SELECT prediction_json, is_correct FROM signals WHERE exit_price IS NOT NULL"
        ).fetchall()
        for row in rows:
            prediction = AgentPrediction.model_validate(json.loads(row["prediction_json"]))
            confidence = max(prediction.probability_up, prediction.probability_down)
            if confidence < 0.55:
                label = "50-55%"
            elif confidence < 0.60:
                label = "55-60%"
            elif confidence < 0.65:
                label = "60-65%"
            elif confidence < 0.70:
                label = "65-70%"
            else:
                label = "70-100%"
            buckets[label].append((confidence, bool(row["is_correct"])))
        return [
            CalibrationBucket(
                probability_range=label,
                count=len(items),
                mean_confidence=sum(x[0] for x in items) / len(items),
                accuracy=sum(x[1] for x in items) / len(items),
            )
            for label, items in buckets.items()
            if items
        ]

    @staticmethod
    def _from_row(row: sqlite3.Row) -> Signal:
        return Signal(
            id=row["id"],
            symbol=row["symbol"],
            created_at=datetime.fromisoformat(row["created_at"]),
            expires_at=datetime.fromisoformat(row["expires_at"]),
            entry_price=row["entry_price"],
            prediction=AgentPrediction.model_validate(json.loads(row["prediction_json"])),
            model_provider=row["model_provider"] if "model_provider" in row.keys() else None,
            model_name=row["model_name"] if "model_name" in row.keys() else None,
            strategy_version=(
                row["strategy_version"]
                if "strategy_version" in row.keys() and row["strategy_version"]
                else "1.0-legacy"
            ),
            exit_price=row["exit_price"],
            actual_direction=Direction(row["actual_direction"]) if row["actual_direction"] else None,
            is_correct=bool(row["is_correct"]) if row["is_correct"] is not None else None,
            brier_score=row["brier_score"],
        )
