import pytest

from btc_agent.indicators import ema, pct_change, rsi, summarize_klines


def test_basic_indicators():
    rising = [float(x) for x in range(1, 31)]
    assert ema(rising, 9) > ema(rising, 21)
    assert rsi(rising) == 100.0
    assert pct_change([100, 110]) == pytest.approx(10.0)


def test_summarize_excludes_open_candle():
    rows = []
    for index in range(60):
        close = 100.0 + index
        rows.append([index, close - 1, close + 1, close - 2, close, 10 + index, index + 1])
    result = summarize_klines(rows)
    assert result["last_closed_price"] == 158.0
    assert result["ema_9"] > result["ema_21"]
