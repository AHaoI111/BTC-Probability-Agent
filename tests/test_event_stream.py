import time

from btc_agent.config import Settings
from btc_agent.market_stream import RealtimeMarketStream


def test_realtime_stream_builds_bullish_composite_score():
    stream = RealtimeMarketStream(Settings(stream_window_seconds=300))
    now_ms = int(time.time() * 1000)
    for index in range(60):
        stream._handle(
            {
                "stream": "btcusdt@aggTrade",
                "data": {
                    "e": "aggTrade",
                    "p": str(100 + index * 0.005),
                    "q": "2",
                    "T": now_ms - (59 - index) * 1000,
                    "m": False,
                },
            }
        )
    stream._handle(
        {
            "stream": "btcusdt@depth20@100ms",
            "data": {
                "bids": [["100", "10"], ["99.9", "8"]],
                "asks": [["100.1", "1"], ["100.2", "1"]],
            },
        }
    )
    features = stream.features()
    assert features["ready"] is True
    assert features["candidate_direction"] == "UP"
    assert features["taker_flow_imbalance"] == 1.0
    assert features["depth_imbalance_10s"] > 0.7
    assert features["composite_score"] > 0.6
