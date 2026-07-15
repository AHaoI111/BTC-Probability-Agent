from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import Any

import httpx

from .config import Settings
from .indicators import summarize_klines


class BinancePublicClient:
    """Read-only Binance public market-data client. It has no trading methods."""

    def __init__(self, config: Settings):
        self.config = config
        self._client = httpx.AsyncClient(timeout=config.request_timeout_seconds)

    async def close(self) -> None:
        await self._client.aclose()

    async def _get(self, base: str, path: str, params: dict[str, Any]) -> Any:
        response = await self._client.get(f"{base.rstrip('/')}{path}", params=params)
        response.raise_for_status()
        return response.json()

    async def _spot_get(self, path: str, params: dict[str, Any]) -> Any:
        try:
            return await self._get(self.config.binance_spot_base_url, path, params)
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code not in {403, 451}:
                raise
            return await self._get(self.config.binance_spot_fallback_url, path, params)

    async def spot_price(self) -> float:
        data = await self._spot_get(
            "/api/v3/ticker/price",
            {"symbol": self.config.symbol},
        )
        return float(data["price"])

    async def price_at(self, moment: datetime) -> float:
        """First aggregate trade at/after the requested instant; fallback to a 1m candle."""
        timestamp_ms = int(moment.astimezone(timezone.utc).timestamp() * 1000)
        try:
            trades = await self._spot_get(
                "/api/v3/aggTrades",
                {"symbol": self.config.symbol, "startTime": timestamp_ms, "limit": 1},
            )
            if trades:
                return float(trades[0]["p"])
        except httpx.HTTPError:
            pass
        rows = await self._spot_get(
            "/api/v3/klines",
            {"symbol": self.config.symbol, "interval": "1m", "startTime": timestamp_ms, "limit": 1},
        )
        if not rows:
            raise RuntimeError("Binance returned no settlement price")
        return float(rows[0][1])

    async def kline_summary(self, interval: str, limit: int = 121) -> dict[str, Any]:
        rows = await self._spot_get(
            "/api/v3/klines",
            {"symbol": self.config.symbol, "interval": interval, "limit": limit},
        )
        return {"interval": interval, **summarize_klines(rows)}

    async def order_book(self, limit: int = 100) -> dict[str, Any]:
        data = await self._spot_get(
            "/api/v3/depth",
            {"symbol": self.config.symbol, "limit": limit},
        )
        bids = [(float(p), float(q)) for p, q in data["bids"]]
        asks = [(float(p), float(q)) for p, q in data["asks"]]
        bid_notionals = [p * q for p, q in bids]
        ask_notionals = [p * q for p, q in asks]
        bid_notional = sum(bid_notionals)
        ask_notional = sum(ask_notionals)
        total = bid_notional + ask_notional
        best_bid, best_ask = bids[0][0], asks[0][0]
        best_bid_qty, best_ask_qty = bids[0][1], asks[0][1]
        mid = (best_ask + best_bid) / 2
        microprice = (
            (best_ask * best_bid_qty + best_bid * best_ask_qty)
            / (best_bid_qty + best_ask_qty)
        )

        def imbalance(levels: int) -> float:
            bid_value = sum(bid_notionals[:levels])
            ask_value = sum(ask_notionals[:levels])
            value = bid_value + ask_value
            return (bid_value - ask_value) / value if value else 0.0

        largest_bid_index = max(range(len(bid_notionals)), key=bid_notionals.__getitem__)
        largest_ask_index = max(range(len(ask_notionals)), key=ask_notionals.__getitem__)
        return {
            "best_bid": best_bid,
            "best_ask": best_ask,
            "spread_bps": round((best_ask - best_bid) / ((best_ask + best_bid) / 2) * 10000, 4),
            "depth_imbalance": round((bid_notional - ask_notional) / total, 5) if total else 0.0,
            "depth_imbalance_top5": round(imbalance(5), 5),
            "depth_imbalance_top20": round(imbalance(20), 5),
            "microprice_bias_bps": round((microprice / mid - 1) * 10000, 5),
            "bid_notional_top100": round(bid_notional, 2),
            "ask_notional_top100": round(ask_notional, 2),
            "largest_bid_wall_notional": round(bid_notionals[largest_bid_index], 2),
            "largest_bid_wall_distance_bps": round(
                (mid - bids[largest_bid_index][0]) / mid * 10000, 3
            ),
            "largest_ask_wall_notional": round(ask_notionals[largest_ask_index], 2),
            "largest_ask_wall_distance_bps": round(
                (asks[largest_ask_index][0] - mid) / mid * 10000, 3
            ),
        }

    async def recent_trade_flow(self, limit: int = 1000) -> dict[str, Any]:
        """Summarize the newest aggregate taker trades; this is a sample, not a fixed window."""
        rows = await self._spot_get(
            "/api/v3/aggTrades",
            {"symbol": self.config.symbol, "limit": limit},
        )
        if not rows:
            return {"available": False, "reason": "No aggregate trades returned"}
        trades = [
            {
                "price": float(x["p"]),
                "quantity": float(x["q"]),
                "time": int(x["T"]),
                # m=true means buyer is maker, so the taker initiated a sell.
                "taker_buy": not bool(x["m"]),
            }
            for x in rows
        ]
        notionals = [x["price"] * x["quantity"] for x in trades]
        total = sum(notionals)
        buy = sum(n for n, x in zip(notionals, trades) if x["taker_buy"])
        sell = total - buy
        ordered = sorted(notionals)
        p95 = ordered[max(0, int(len(ordered) * 0.95) - 1)]
        large_threshold = max(100_000.0, p95)
        large_buy = sum(
            n for n, x in zip(notionals, trades) if n >= large_threshold and x["taker_buy"]
        )
        large_sell = sum(
            n for n, x in zip(notionals, trades) if n >= large_threshold and not x["taker_buy"]
        )
        duration = max(0.001, (trades[-1]["time"] - trades[0]["time"]) / 1000)
        now_ms = int(datetime.now(timezone.utc).timestamp() * 1000)
        return {
            "available": True,
            "sample_trade_count": len(trades),
            "sample_duration_seconds": round(duration, 3),
            "freshness_ms": max(0, now_ms - trades[-1]["time"]),
            "notional_per_second": round(total / duration, 2),
            "taker_buy_notional": round(buy, 2),
            "taker_sell_notional": round(sell, 2),
            "taker_buy_sell_ratio": round(buy / sell, 5) if sell else None,
            "cvd_notional": round(buy - sell, 2),
            "net_taker_flow_ratio": round((buy - sell) / total, 5) if total else 0.0,
            "large_trade_threshold": round(large_threshold, 2),
            "large_buy_notional": round(large_buy, 2),
            "large_sell_notional": round(large_sell, 2),
            "large_trade_imbalance": round(
                (large_buy - large_sell) / (large_buy + large_sell), 5
            ) if large_buy + large_sell else 0.0,
            "sample_price_change_bps": round(
                (trades[-1]["price"] / trades[0]["price"] - 1) * 10000, 4
            ),
            "quality_note": (
                "Latest 1000 aggregate trades; duration varies with activity. "
                "Use freshness and duration, and do not interpret it as a fixed 5-minute window."
            ),
        }

    async def derivatives(self) -> dict[str, Any]:
        symbol = self.config.symbol
        try:
            premium, ratios, taker, oi = await asyncio.gather(
                self._get(
                    self.config.binance_futures_base_url,
                    "/fapi/v1/premiumIndex",
                    {"symbol": symbol},
                ),
                self._get(
                    self.config.binance_futures_base_url,
                    "/futures/data/globalLongShortAccountRatio",
                    {"symbol": symbol, "period": "5m", "limit": 12},
                ),
                self._get(
                    self.config.binance_futures_base_url,
                    "/futures/data/takerlongshortRatio",
                    {"symbol": symbol, "period": "5m", "limit": 12},
                ),
                self._get(
                    self.config.binance_futures_base_url,
                    "/futures/data/openInterestHist",
                    {"symbol": symbol, "period": "5m", "limit": 12},
                ),
            )
        except httpx.HTTPError as exc:
            return {
                "available": False,
                "reason": f"Binance futures public data unavailable: {type(exc).__name__}",
                "instruction": "Reduce confidence and rely on spot observations; never infer missing values.",
            }
        oi_values = [float(x["sumOpenInterestValue"]) for x in oi]
        oi_change = (oi_values[-1] / oi_values[0] - 1) * 100 if len(oi_values) > 1 and oi_values[0] else 0
        return {
            "available": True,
            "mark_price": float(premium["markPrice"]),
            "index_price": float(premium["indexPrice"]),
            "funding_rate_pct": round(float(premium["lastFundingRate"]) * 100, 6),
            "global_long_short_ratio": float(ratios[-1]["longShortRatio"]),
            "global_long_account_pct": round(float(ratios[-1]["longAccount"]) * 100, 3),
            "taker_buy_sell_ratio": float(taker[-1]["buySellRatio"]),
            "open_interest_value_change_55m_pct": round(oi_change, 5),
        }
