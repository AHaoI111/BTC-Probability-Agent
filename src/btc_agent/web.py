from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .config import Settings
from .agent import prediction_for_chinese_display
from .service import SignalService, seconds_until_next_boundary

ASSETS = Path(__file__).with_name("web_assets")


def create_app(config: Settings) -> FastAPI:
    state: dict[str, object] = {"last_error": None, "next_run_at": None}

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        service = SignalService(config)
        app.state.service = service
        app.state.monitor = None

        async def background() -> None:
            while True:
                try:
                    await service.settle_due()
                    if not config.selected_api_key:
                        raise RuntimeError("所选模型提供商的 API Key 尚未配置")
                    await service.generate()
                    state["last_error"] = None
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    state["last_error"] = str(exc)
                delay = seconds_until_next_boundary(config.run_interval_minutes)
                state["next_run_at"] = (
                    datetime.now(timezone.utc) + timedelta(seconds=delay)
                ).isoformat()
                await asyncio.sleep(delay)

        if config.signal_mode.lower() == "event":
            from .event_monitor import EventSignalMonitor

            monitor = EventSignalMonitor(service)
            app.state.monitor = monitor
            task = asyncio.create_task(monitor.run(), name="event-signal-monitor")
        else:
            task = asyncio.create_task(background(), name="signal-scheduler")
        yield
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        await service.close()

    app = FastAPI(title="BTC ReAct Signal Agent", lifespan=lifespan)
    app.mount("/static", StaticFiles(directory=ASSETS), name="static")

    @app.middleware("http")
    async def disable_dashboard_cache(request: Request, call_next):
        response = await call_next(request)
        if request.url.path == "/" or request.url.path.startswith("/static/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/", response_class=HTMLResponse)
    async def index() -> HTMLResponse:
        return HTMLResponse((ASSETS / "index.html").read_text(encoding="utf-8"))

    @app.get("/api/overview")
    async def overview(request: Request) -> JSONResponse:
        service: SignalService = request.app.state.service
        monitor = request.app.state.monitor
        recent = service.repo.recent(50)
        serialized = []
        for signal in recent:
            item = signal.model_dump(mode="json")
            item["prediction"] = prediction_for_chinese_display(signal.prediction).model_dump(
                mode="json"
            )
            serialized.append(item)
        payload = {
            "provider": config.model_provider,
            "model": config.selected_model,
            "symbol": config.symbol,
            "horizon_minutes": config.horizon_minutes,
            "last_error": state["last_error"],
            "next_run_at": state["next_run_at"],
            "latest": serialized[0] if serialized else None,
            "performance": service.repo.performance().model_dump(mode="json"),
            "calibration": [x.model_dump(mode="json") for x in service.repo.calibration()],
            "history": serialized,
            "monitor": monitor.snapshot() if monitor else {"mode": "fixed", "status": "running"},
            "candidates": service.repo.recent_candidates(8),
        }
        return JSONResponse(payload)

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    return app
