from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta, timezone

from .agent import build_agent, run_prediction
from .binance import BinancePublicClient
from .config import Settings
from .database import SignalRepository
from .models import AgentPrediction, Direction, Signal

logger = logging.getLogger(__name__)


class SignalService:
    def __init__(self, config: Settings):
        self.config = config
        self.client = BinancePublicClient(config)
        self.repo = SignalRepository(config.database_path)
        self.agent = build_agent(self.client, self.repo, config)
        self._generation_lock = asyncio.Lock()

    async def close(self) -> None:
        await self.client.close()
        self.repo.close()

    async def settle_due(self) -> list[Signal]:
        settled: list[Signal] = []
        for pending in self.repo.pending():
            try:
                exit_price = await self.client.price_at(pending.expires_at)
                item = self.repo.settle(pending.id or 0, exit_price)
                settled.append(item)
                logger.info("Settled signal %s: %s correct=%s", item.id, item.actual_direction, item.is_correct)
            except Exception:
                logger.exception("Could not settle signal %s; it will be retried", pending.id)
        return settled

    async def generate(self) -> Signal:
        async with self._generation_lock:
            await self.settle_due()
            prediction = await run_prediction(
                self.agent, self.config.symbol, self.config.horizon_minutes
            )
            # Lock the reference price after analysis, close to when the user sees the signal.
            entry_price = await self.client.spot_price()
            now = datetime.now(timezone.utc)
            signal = Signal(
                symbol=self.config.symbol,
                created_at=now,
                expires_at=now + timedelta(minutes=self.config.horizon_minutes),
                entry_price=entry_price,
                prediction=prediction,
                model_provider=self.config.model_provider,
                model_name=self.config.selected_model,
            )
            return self.repo.add(signal)

    async def evaluate_candidate(
        self, candidate: dict[str, object]
    ) -> tuple[AgentPrediction, Signal | None, str]:
        """Ask the LLM to confirm an event candidate and publish only when gates pass."""
        async with self._generation_lock:
            await self.settle_due()
            prediction = await run_prediction(
                self.agent,
                self.config.symbol,
                self.config.horizon_minutes,
                candidate_context=candidate,
            )
            expected_direction = Direction(str(candidate["candidate_direction"]))
            probability = max(prediction.probability_up, prediction.probability_down)
            if prediction.direction != expected_direction:
                return prediction, None, "大模型方向与本地候选方向不一致，拒绝发布"
            if probability < self.config.min_signal_probability:
                return (
                    prediction,
                    None,
                    f"大模型概率{probability:.1%}低于发布门槛{self.config.min_signal_probability:.1%}",
                )
            entry_price = await self.client.spot_price()
            now = datetime.now(timezone.utc)
            signal = Signal(
                symbol=self.config.symbol,
                created_at=now,
                expires_at=now + timedelta(minutes=self.config.horizon_minutes),
                entry_price=entry_price,
                prediction=prediction,
                model_provider=self.config.model_provider,
                model_name=self.config.selected_model,
                strategy_version="3.0-event-driven",
            )
            return prediction, self.repo.add(signal), "候选方向一致且概率达到发布门槛"

    async def run_forever(self) -> None:
        if self.config.signal_mode.lower() == "event":
            from .event_monitor import EventSignalMonitor

            monitor = EventSignalMonitor(self)
            await monitor.run()
            return
        while True:
            try:
                signal = await self.generate()
                print(format_signal(signal), flush=True)
            except Exception:
                logger.exception("Signal cycle failed")
            await asyncio.sleep(seconds_until_next_boundary(self.config.run_interval_minutes))


def seconds_until_next_boundary(interval_minutes: int, now: datetime | None = None) -> float:
    """Seconds until the next wall-clock interval boundary in UTC."""
    current = now or datetime.now(timezone.utc)
    period = interval_minutes * 60
    timestamp = current.timestamp()
    return max(1.0, (int(timestamp // period) + 1) * period - timestamp)


def format_signal(signal: Signal) -> str:
    p = signal.prediction
    evidence = "\n".join(f"  + {item}" for item in p.supporting_evidence)
    conflicts = "\n".join(f"  - {item}" for item in p.conflicting_evidence) or "  - 无"
    return (
        f"\n[{signal.created_at.astimezone().strftime('%Y-%m-%d %H:%M:%S %Z')}] "
        f"{signal.symbol} / {signal.expires_at.astimezone().strftime('%H:%M:%S')} 结算\n"
        f"方向: {'看多' if p.direction.value == 'UP' else '看空'} | 看多 {p.probability_up:.1%} | 看空 {p.probability_down:.1%} "
        f"| 置信度 {p.confidence}\n"
        f"参考入场价: {signal.entry_price:.2f}\n"
        f"判断: {p.thesis}\n支持证据:\n{evidence}\n冲突/风险:\n{conflicts}\n"
        "提示: 仅为概率研究结果，不构成投资建议。"
    )
