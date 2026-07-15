from __future__ import annotations

import argparse
import asyncio
import logging

from .config import settings
from .service import SignalService, format_signal


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Read-only BTC direction probability agent")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("once", help="Generate one signal and settle any expired signals")
    sub.add_parser("run", help="Generate signals continuously at the configured interval")
    sub.add_parser("web", help="Start the dashboard and background 10-minute agent")
    history = sub.add_parser("history", help="Show recent signals and performance")
    history.add_argument("--limit", type=int, default=20)
    sub.add_parser("settle", help="Only settle expired signals")
    return parser.parse_args()


async def async_main(args: argparse.Namespace) -> None:
    service = SignalService(settings)
    try:
        if args.command == "once":
            if not settings.selected_api_key:
                raise SystemExit("The selected model provider API key is missing; check .env")
            print(format_signal(await service.generate()))
        elif args.command == "run":
            if not settings.selected_api_key:
                raise SystemExit("The selected model provider API key is missing; check .env")
            await service.run_forever()
        elif args.command == "settle":
            settled = await service.settle_due()
            print(f"已结算 {len(settled)} 条信号")
        elif args.command == "history":
            print(service.repo.performance().model_dump_json(indent=2))
            print("calibration_buckets:")
            for bucket in service.repo.calibration():
                print(bucket.model_dump_json(indent=2))
            for signal in service.repo.recent(args.limit):
                print(signal.model_dump_json(indent=2))
    finally:
        await service.close()


def main() -> None:
    args = parse_args()
    logging.basicConfig(
        level=getattr(logging, settings.log_level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    if args.command == "web":
        import uvicorn

        from .web import create_app

        uvicorn.run(create_app(settings), host=settings.web_host, port=settings.web_port)
    else:
        asyncio.run(async_main(args))


if __name__ == "__main__":
    main()
