from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any

from .market_stream import RealtimeMarketStream

if TYPE_CHECKING:
    from .service import SignalService

logger = logging.getLogger(__name__)


class EventSignalMonitor:
    def __init__(self, service: "SignalService"):
        self.service = service
        self.config = service.config
        self.stream = RealtimeMarketStream(self.config)
        self.last_features: dict[str, Any] = {"ready": False, "reason": "尚未启动"}
        self.status = "starting"
        self.confirmation_count = 0
        self.confirmation_direction: str | None = None
        self.last_evaluation_at: datetime | None = None
        self.last_published_at = service.repo.latest_signal_time()

    async def run(self) -> None:
        stream_task = asyncio.create_task(self.stream.run(), name="binance-market-stream")
        try:
            while True:
                await self._tick()
                await asyncio.sleep(self.config.monitor_interval_seconds)
        finally:
            stream_task.cancel()
            await asyncio.gather(stream_task, return_exceptions=True)

    async def _tick(self) -> None:
        await self.service.settle_due()
        features = self.stream.features()
        self.last_features = features
        if not features.get("ready"):
            self.status = "warming_up" if self.stream.connected else "disconnected"
            self._reset_confirmation()
            return

        score = float(features["composite_score"])
        direction = str(features["candidate_direction"])
        if abs(score) < self.config.candidate_score_threshold:
            self.status = "observing"
            self._reset_confirmation()
            return

        now = datetime.now(timezone.utc)
        if self.last_published_at:
            elapsed = (now - self.last_published_at).total_seconds()
            if elapsed < self.config.signal_cooldown_seconds:
                self.status = "signal_cooldown"
                self._reset_confirmation()
                return
        if self.service.repo.active_count() >= self.config.max_active_signals:
            self.status = "active_signal_limit"
            self._reset_confirmation()
            return
        if self.last_evaluation_at:
            elapsed = (now - self.last_evaluation_at).total_seconds()
            if elapsed < self.config.llm_evaluation_cooldown_seconds:
                self.status = "model_cooldown"
                self._reset_confirmation()
                return
        if not self.config.selected_api_key:
            self.status = "missing_api_key"
            self._reset_confirmation()
            return

        if direction == self.confirmation_direction:
            self.confirmation_count += 1
        else:
            self.confirmation_direction = direction
            self.confirmation_count = 1

        candidate_id = self.service.repo.record_candidate(
            score=score,
            direction=direction,
            features=features,
            status="waiting_confirmation",
            note=f"连续确认 {self.confirmation_count}/{self.config.signal_confirmation_count}",
        )
        if self.confirmation_count < self.config.signal_confirmation_count:
            self.status = "candidate_confirming"
            return

        self.status = "llm_confirming"
        self.last_evaluation_at = now
        try:
            prediction, signal, reason = await self.service.evaluate_candidate(features)
            probability = max(prediction.probability_up, prediction.probability_down)
            if signal:
                self.status = "signal_published"
                self.last_published_at = signal.created_at
                self.service.repo.update_candidate(
                    candidate_id,
                    "published",
                    probability=probability,
                    signal_id=signal.id,
                    note=reason,
                )
                logger.info("Event signal published: %s %.1f%%", signal.prediction.direction, probability * 100)
            else:
                self.status = "llm_rejected"
                self.service.repo.update_candidate(
                    candidate_id, "rejected", probability=probability, note=reason
                )
        except Exception as exc:
            self.status = "error"
            self.service.repo.update_candidate(
                candidate_id, "error", note=f"{type(exc).__name__}: {exc}"
            )
            logger.exception("Candidate evaluation failed")
        finally:
            self._reset_confirmation()

    def snapshot(self) -> dict[str, Any]:
        now = datetime.now(timezone.utc)
        signal_cooldown_remaining = 0.0
        if self.last_published_at:
            elapsed = (now - self.last_published_at).total_seconds()
            signal_cooldown_remaining = max(0.0, self.config.signal_cooldown_seconds - elapsed)
        return {
            "mode": "event",
            "status": self.status,
            "confirmation_count": self.confirmation_count,
            "confirmation_required": self.config.signal_confirmation_count,
            "score_threshold": self.config.candidate_score_threshold,
            "min_probability": self.config.min_signal_probability,
            "signal_cooldown_seconds": self.config.signal_cooldown_seconds,
            "signal_cooldown_remaining": round(signal_cooldown_remaining, 1),
            "max_active_signals": self.config.max_active_signals,
            "features": self.last_features,
            "stream_connected": self.stream.connected,
            "stream_error": self.stream.last_error,
        }

    def _reset_confirmation(self) -> None:
        self.confirmation_count = 0
        self.confirmation_direction = None
