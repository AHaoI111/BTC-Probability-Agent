from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

import btc_agent.service as service_module
from btc_agent.config import Settings
from btc_agent.event_monitor import EventSignalMonitor
from btc_agent.models import AgentPrediction, Direction, Signal
from btc_agent.service import SignalService


def make_prediction(direction: Direction, probability: float) -> AgentPrediction:
    return AgentPrediction(
        probability_up=probability if direction == Direction.UP else 1 - probability,
        probability_down=1 - probability if direction == Direction.UP else probability,
        direction=direction,
        confidence="MEDIUM",
        thesis="实时成交流和订单簿同时支持当前候选方向。",
        supporting_evidence=["主动成交流方向一致", "订单簿压力方向一致"],
        conflicting_evidence=["中期趋势仍需要继续确认"],
        invalidation_conditions=["主动成交流发生明显反转"],
    )


@pytest.mark.asyncio
async def test_event_candidate_publishes_only_after_probability_gate(tmp_path, monkeypatch):
    config = Settings(
        model_provider="openai",
        openai_api_key="test",
        database_path=Path(tmp_path / "events.db"),
        min_signal_probability=0.58,
    )
    service = SignalService(config)

    async def fake_prediction(*_args, **_kwargs):
        return make_prediction(Direction.UP, 0.60)

    async def fake_price():
        return 62_000.0

    monkeypatch.setattr(service_module, "run_prediction", fake_prediction)
    monkeypatch.setattr(service.client, "spot_price", fake_price)
    prediction, signal, _reason = await service.evaluate_candidate(
        {"candidate_direction": "UP", "composite_score": 0.7}
    )
    assert prediction.probability_up == 0.60
    assert signal is not None
    assert signal.strategy_version == "3.0-event-driven"
    await service.close()


@pytest.mark.asyncio
async def test_event_candidate_is_rejected_when_model_disagrees(tmp_path, monkeypatch):
    config = Settings(
        model_provider="openai",
        openai_api_key="test",
        database_path=Path(tmp_path / "events.db"),
    )
    service = SignalService(config)

    async def fake_prediction(*_args, **_kwargs):
        return make_prediction(Direction.DOWN, 0.65)

    monkeypatch.setattr(service_module, "run_prediction", fake_prediction)
    _prediction, signal, reason = await service.evaluate_candidate(
        {"candidate_direction": "UP", "composite_score": 0.7}
    )
    assert signal is None
    assert "方向" in reason
    await service.close()


@pytest.mark.asyncio
async def test_five_minute_publish_cooldown_survives_restart(tmp_path, monkeypatch):
    config = Settings(
        model_provider="openai",
        openai_api_key="test",
        database_path=Path(tmp_path / "cooldown.db"),
        signal_cooldown_seconds=300,
        max_active_signals=2,
    )
    service = SignalService(config)
    now = datetime.now(timezone.utc)
    service.repo.add(
        Signal(
            symbol="BTCUSDT",
            created_at=now,
            expires_at=now + timedelta(minutes=10),
            entry_price=62_000,
            prediction=make_prediction(Direction.UP, 0.60),
        )
    )
    monitor = EventSignalMonitor(service)

    async def no_settlement():
        return []

    monkeypatch.setattr(service, "settle_due", no_settlement)
    monkeypatch.setattr(
        monitor.stream,
        "features",
        lambda: {
            "ready": True,
            "composite_score": 0.8,
            "candidate_direction": "UP",
        },
    )
    await monitor._tick()
    assert monitor.status == "signal_cooldown"
    assert service.repo.recent_candidates(1) == []
    assert monitor.snapshot()["signal_cooldown_remaining"] > 290
    await service.close()
