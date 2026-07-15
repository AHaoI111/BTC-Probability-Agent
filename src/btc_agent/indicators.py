from __future__ import annotations

import math
import statistics
from collections.abc import Sequence


def ema(values: Sequence[float], period: int) -> float:
    if not values:
        raise ValueError("values cannot be empty")
    alpha = 2 / (period + 1)
    result = float(values[0])
    for value in values[1:]:
        result = alpha * float(value) + (1 - alpha) * result
    return result


def rsi(values: Sequence[float], period: int = 14) -> float:
    if len(values) < 2:
        return 50.0
    changes = [b - a for a, b in zip(values, values[1:])]
    sample = changes[-period:]
    gains = sum(max(x, 0) for x in sample) / len(sample)
    losses = sum(max(-x, 0) for x in sample) / len(sample)
    if losses == 0:
        return 100.0 if gains > 0 else 50.0
    return 100 - 100 / (1 + gains / losses)


def pct_change(values: Sequence[float], periods: int = 1) -> float:
    if len(values) <= periods or values[-periods - 1] == 0:
        return 0.0
    return (values[-1] / values[-periods - 1] - 1) * 100


def realized_volatility(values: Sequence[float], window: int = 20) -> float:
    sample = values[-(window + 1):]
    if len(sample) < 3:
        return 0.0
    returns = [math.log(b / a) for a, b in zip(sample, sample[1:]) if a > 0 and b > 0]
    return statistics.pstdev(returns) * 100 if len(returns) > 1 else 0.0


def summarize_klines(raw: list[list[object]]) -> dict[str, float | int]:
    if not raw:
        raise ValueError("empty kline response")
    closed = raw[:-1] if len(raw) > 2 else raw
    closes = [float(row[4]) for row in closed]
    highs = [float(row[2]) for row in closed]
    lows = [float(row[3]) for row in closed]
    volumes = [float(row[5]) for row in closed]
    last = closes[-1]
    ema9 = ema(closes[-60:], 9)
    ema21 = ema(closes[-80:], 21)
    ema50 = ema(closes[-120:], 50)
    vol_base = statistics.fmean(volumes[-21:-1]) if len(volumes) > 2 else volumes[-1]
    ranges = [(h - l) / c * 100 for h, l, c in zip(highs[-14:], lows[-14:], closes[-14:]) if c]
    return {
        "last_closed_price": round(last, 4),
        "return_1_bar_pct": round(pct_change(closes, 1), 5),
        "return_3_bar_pct": round(pct_change(closes, 3), 5),
        "return_12_bar_pct": round(pct_change(closes, min(12, len(closes) - 1)), 5),
        "rsi_14": round(rsi(closes), 3),
        "ema_9": round(ema9, 4),
        "ema_21": round(ema21, 4),
        "ema_50": round(ema50, 4),
        "price_vs_ema21_pct": round((last / ema21 - 1) * 100, 5),
        "ema9_vs_ema21_pct": round((ema9 / ema21 - 1) * 100, 5),
        "ema21_vs_ema50_pct": round((ema21 / ema50 - 1) * 100, 5),
        "realized_volatility_pct": round(realized_volatility(closes), 5),
        "avg_range_pct": round(statistics.fmean(ranges), 5),
        "volume_ratio": round(volumes[-1] / vol_base, 4) if vol_base else 1.0,
        "bars_used": len(closes),
    }

