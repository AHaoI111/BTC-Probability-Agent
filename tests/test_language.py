import json
from types import SimpleNamespace

import pytest

import btc_agent.agent as agent_module
from btc_agent.agent import (
    _collect_market_observations,
    _parse_prediction,
    prediction_for_chinese_display,
    prediction_is_chinese,
    run_prediction,
)
from btc_agent.models import AgentPrediction, Direction


def test_pure_english_fragments_are_hidden_for_web_display():
    prediction = AgentPrediction(
        probability_up=0.55,
        probability_down=0.45,
        direction=Direction.UP,
        confidence="MEDIUM",
        thesis="短线结构温和偏多，但仍然需要关注回撤风险。",
        supporting_evidence=["EMA 多头排列", "主动买入成交有所增强"],
        conflicting_evidence=["Derivatives data unavailable"],
        invalidation_conditions=["Price falls below EMA50"],
    )
    assert prediction_is_chinese(prediction) is False
    localized = prediction_for_chinese_display(prediction)
    assert prediction_is_chinese(localized) is True
    assert "Derivatives data unavailable" not in localized.conflicting_evidence


def valid_prediction_data() -> dict[str, object]:
    return {
        "probability_up": 0.59,
        "probability_down": 0.41,
        "direction": "UP",
        "confidence": "MEDIUM",
        "thesis": "短线主动买入增强，未来十分钟温和偏多。",
        "supporting_evidence": ["主动买入成交增强", "盘口买方深度略占优势"],
        "conflicting_evidence": ["中周期趋势仍然偏弱"],
        "invalidation_conditions": ["主动卖出成交显著反超"],
    }


@pytest.mark.asyncio
async def test_market_bundle_collects_all_sections_and_degrades_one_failure():
    class FakeClient:
        async def kline_summary(self, interval):
            if interval == "4h":
                raise RuntimeError("unavailable")
            return {"interval": interval, "rsi": 50}

        async def recent_trade_flow(self):
            return {"available": True, "cvd_notional": 1}

        async def order_book(self):
            return {"depth_imbalance_top20": 0.1}

        async def derivatives(self):
            return {"available": True, "funding_rate_pct": 0.01}

    class FakeRepo:
        def performance(self):
            return SimpleNamespace(model_dump=lambda **_kwargs: {"settled_count": 3})

        def calibration(self):
            return [SimpleNamespace(model_dump=lambda **_kwargs: {"count": 3})]

    bundle = await _collect_market_observations(FakeClient(), FakeRepo())
    assert bundle["klines"]["1m"]["interval"] == "1m"
    assert bundle["klines"]["4h"]["available"] is False
    assert bundle["trade_flow"]["available"] is True
    assert bundle["order_book"]["depth_imbalance_top20"] == 0.1
    assert bundle["derivatives"]["available"] is True
    assert bundle["recent_performance"]["overall"]["settled_count"] == 3
    assert bundle["observation_latency_ms"] >= 0


def test_parse_prediction_accepts_dict_fenced_json_and_wrapper():
    data = valid_prediction_data()
    assert _parse_prediction(data).direction == Direction.UP
    fenced = f"```json\n{json.dumps(data, ensure_ascii=False)}\n```"
    assert _parse_prediction(fenced).direction == Direction.UP
    assert _parse_prediction({"prediction": data}).direction == Direction.UP


@pytest.mark.asyncio
async def test_run_prediction_retries_after_invalid_provider_output(monkeypatch):
    outputs = iter(["", valid_prediction_data()])

    async def fake_run(*_args, **_kwargs):
        return SimpleNamespace(final_output=next(outputs))

    monkeypatch.setattr(agent_module.Runner, "run", fake_run)
    prediction = await run_prediction(object(), "BTCUSDT", 10)
    assert prediction.direction == Direction.UP
