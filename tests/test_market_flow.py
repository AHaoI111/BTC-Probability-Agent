from datetime import datetime, timezone

import pytest

from btc_agent.binance import BinancePublicClient
from btc_agent.config import Settings
from btc_agent.service import seconds_until_next_boundary


@pytest.mark.asyncio
async def test_recent_trade_flow_distinguishes_taker_side(monkeypatch):
    client = BinancePublicClient(Settings())
    now_ms = int(datetime.now(timezone.utc).timestamp() * 1000)
    rows = [
        {"p": "100", "q": "2", "T": now_ms - 2000, "m": False},  # taker buy
        {"p": "101", "q": "1", "T": now_ms - 1000, "m": True},   # taker sell
        {"p": "102", "q": "3", "T": now_ms, "m": False},         # taker buy
    ]

    async def fake_spot_get(_path, _params):
        return rows

    monkeypatch.setattr(client, "_spot_get", fake_spot_get)
    result = await client.recent_trade_flow()
    await client.close()

    assert result["available"] is True
    assert result["sample_trade_count"] == 3
    assert result["sample_duration_seconds"] == 2.0
    assert result["taker_buy_notional"] == 506.0
    assert result["taker_sell_notional"] == 101.0
    assert result["cvd_notional"] == 405.0
    assert result["net_taker_flow_ratio"] > 0


def test_scheduler_aligns_to_wall_clock_boundary():
    now = datetime(2026, 7, 14, 12, 3, 0, tzinfo=timezone.utc)
    assert seconds_until_next_boundary(10, now) == 420.0
