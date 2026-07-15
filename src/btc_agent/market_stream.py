from __future__ import annotations

import asyncio
import json
import logging
import math
import time
from collections import deque
from dataclasses import dataclass
from typing import Any

import websockets

from .config import Settings

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class StreamTrade:
    timestamp: float
    price: float
    notional: float
    taker_buy: bool


class RealtimeMarketStream:
    """Maintains rolling, read-only Binance trade and depth observations."""

    def __init__(self, config: Settings):
        self.config = config
        self.trades: deque[StreamTrade] = deque(maxlen=50_000)
        self.depth: deque[tuple[float, float, float]] = deque(maxlen=10_000)
        self.best_bid: float | None = None
        self.best_ask: float | None = None
        self.connected = False
        self.last_message_at: float | None = None
        self.last_error: str | None = None

    @property
    def url(self) -> str:
        symbol = self.config.symbol.lower()
        streams = f"{symbol}@aggTrade/{symbol}@depth20@100ms/{symbol}@bookTicker"
        return f"{self.config.market_stream_base_url}?streams={streams}"

    async def run(self) -> None:
        backoff = 1.0
        while True:
            try:
                async with websockets.connect(
                    self.url,
                    ping_interval=20,
                    ping_timeout=20,
                    close_timeout=5,
                    max_queue=4096,
                ) as socket:
                    self.connected = True
                    self.last_error = None
                    backoff = 1.0
                    async for raw in socket:
                        self._handle(json.loads(raw))
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                self.connected = False
                self.last_error = f"{type(exc).__name__}: {exc}"
                logger.warning("Market WebSocket disconnected: %s", self.last_error)
                await asyncio.sleep(backoff)
                backoff = min(backoff * 2, 30)

    def _handle(self, payload: dict[str, Any]) -> None:
        stream = str(payload.get("stream", ""))
        data = payload.get("data", payload)
        now = time.time()
        self.last_message_at = now
        self._prune(now)
        if stream.endswith("@aggTrade") or data.get("e") == "aggTrade":
            price = float(data["p"])
            quantity = float(data["q"])
            self.trades.append(
                StreamTrade(
                    timestamp=int(data["T"]) / 1000,
                    price=price,
                    notional=price * quantity,
                    taker_buy=not bool(data["m"]),
                )
            )
        elif "@depth20" in stream and data.get("bids") and data.get("asks"):
            bids = [(float(p), float(q)) for p, q in data["bids"]]
            asks = [(float(p), float(q)) for p, q in data["asks"]]
            bid_value = sum(p * q for p, q in bids)
            ask_value = sum(p * q for p, q in asks)
            total = bid_value + ask_value
            imbalance = (bid_value - ask_value) / total if total else 0.0
            bid, bid_qty = bids[0]
            ask, ask_qty = asks[0]
            mid = (bid + ask) / 2
            microprice = (ask * bid_qty + bid * ask_qty) / (bid_qty + ask_qty)
            microprice_bias = (microprice / mid - 1) * 10_000
            self.depth.append((now, imbalance, microprice_bias))
        elif stream.endswith("@bookTicker"):
            self.best_bid = float(data["b"])
            self.best_ask = float(data["a"])

    def _prune(self, now: float) -> None:
        cutoff = now - self.config.stream_window_seconds
        while self.trades and self.trades[0].timestamp < cutoff:
            self.trades.popleft()
        while self.depth and self.depth[0][0] < cutoff:
            self.depth.popleft()

    def features(self) -> dict[str, Any]:
        now = time.time()
        self._prune(now)
        freshness = now - self.last_message_at if self.last_message_at else None
        recent = [trade for trade in self.trades if trade.timestamp >= now - 60]
        if len(recent) < 20 or not self.depth:
            return {
                "ready": False,
                "connected": self.connected,
                "trade_count_60s": len(recent),
                "freshness_seconds": round(freshness, 3) if freshness is not None else None,
                "last_error": self.last_error,
                "reason": "实时窗口正在预热，至少需要20笔成交和订单簿数据。",
            }

        total = sum(item.notional for item in recent)
        buy = sum(item.notional for item in recent if item.taker_buy)
        sell = total - buy
        flow = (buy - sell) / total if total else 0.0
        duration = max(0.001, recent[-1].timestamp - recent[0].timestamp)
        price_change_bps = (recent[-1].price / recent[0].price - 1) * 10_000
        momentum = math.tanh(price_change_bps / 12)

        depth_recent = [item for item in self.depth if item[0] >= now - 10]
        depth_imbalance = sum(item[1] for item in depth_recent) / len(depth_recent)
        microprice_bias = sum(item[2] for item in depth_recent) / len(depth_recent)

        notionals = sorted(item.notional for item in recent)
        p95 = notionals[max(0, int(len(notionals) * 0.95) - 1)]
        large_threshold = max(100_000.0, p95)
        large_buy = sum(x.notional for x in recent if x.taker_buy and x.notional >= large_threshold)
        large_sell = sum(x.notional for x in recent if not x.taker_buy and x.notional >= large_threshold)
        large_total = large_buy + large_sell
        large_imbalance = (large_buy - large_sell) / large_total if large_total else 0.0

        current_30 = sum(x.notional for x in self.trades if x.timestamp >= now - 30) / 30
        previous = [x for x in self.trades if now - 120 <= x.timestamp < now - 30]
        previous_rate = sum(x.notional for x in previous) / 90 if previous else current_30
        volume_ratio = current_30 / previous_rate if previous_rate else 1.0
        volume_pressure = flow * math.tanh(max(0.0, math.log(max(volume_ratio, 1e-6))))

        score = (
            0.30 * flow
            + 0.20 * depth_imbalance
            + 0.20 * momentum
            + 0.15 * large_imbalance
            + 0.15 * volume_pressure
        )
        spread_bps = None
        if self.best_bid and self.best_ask:
            spread_bps = (self.best_ask - self.best_bid) / ((self.best_ask + self.best_bid) / 2) * 10_000
        return {
            "ready": True,
            "connected": self.connected,
            "composite_score": round(max(-1.0, min(1.0, score)), 5),
            "candidate_direction": "UP" if score > 0 else "DOWN",
            "trade_count_60s": len(recent),
            "sample_duration_seconds": round(duration, 3),
            "freshness_seconds": round(freshness or 0.0, 3),
            "taker_flow_imbalance": round(flow, 5),
            "cvd_notional_60s": round(buy - sell, 2),
            "price_change_bps_60s": round(price_change_bps, 4),
            "momentum_score": round(momentum, 5),
            "depth_imbalance_10s": round(depth_imbalance, 5),
            "microprice_bias_bps_10s": round(microprice_bias, 5),
            "large_trade_imbalance_60s": round(large_imbalance, 5),
            "volume_rate_ratio": round(volume_ratio, 4),
            "spread_bps": round(spread_bps, 5) if spread_bps is not None else None,
        }
