"""Short, read-only diagnostic for the Binance event stream."""

import asyncio
from contextlib import suppress

from btc_agent.config import settings
from btc_agent.market_stream import RealtimeMarketStream


async def main() -> None:
    stream = RealtimeMarketStream(settings)
    task = asyncio.create_task(stream.run())
    try:
        await asyncio.sleep(10)
        features = stream.features()
        allowed = {
            "ready",
            "connected",
            "composite_score",
            "candidate_direction",
            "trade_count_60s",
            "freshness_seconds",
            "last_error",
            "reason",
        }
        print({key: value for key, value in features.items() if key in allowed})
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task


if __name__ == "__main__":
    asyncio.run(main())
