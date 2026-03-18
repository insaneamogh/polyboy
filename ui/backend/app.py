"""
FastAPI application factory.
Creates the app, wires CORS, routes, WebSocket endpoint, and static file serving.
"""
from __future__ import annotations

import os
import logging
from pathlib import Path

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse

from ui.backend.state import BotState
from ui.backend.ws import ConnectionManager

log = logging.getLogger(__name__)

_FRONTEND_DIST = Path(__file__).parent.parent / "frontend" / "dist"


def create_app(state: BotState, ws_manager: ConnectionManager) -> FastAPI:
    app = FastAPI(
        title="Polybot UI",
        description="Production trading dashboard for Polymarket + Binance bot",
        version="1.0.0",
    )

    # ── CORS (allow Vite dev server during development) ────────────────────────
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # ── REST routers ───────────────────────────────────────────────────────────
    from ui.backend.routes.portfolio import router as portfolio_router
    from ui.backend.routes.positions import router as positions_router
    from ui.backend.routes.trades import router as trades_router
    from ui.backend.routes.signals import router as signals_router
    from ui.backend.routes.strategies import router as strategies_router
    from ui.backend.routes.risk import router as risk_router
    from ui.backend.routes.markets import router as markets_router

    for r in [
        portfolio_router,
        positions_router,
        trades_router,
        signals_router,
        strategies_router,
        risk_router,
        markets_router,
    ]:
        app.include_router(r, prefix="/api")

    # ── WebSocket endpoint ─────────────────────────────────────────────────────
    @app.websocket("/ws")
    async def websocket_endpoint(websocket: WebSocket):
        await ws_manager.connect(websocket)
        # Send full state snapshot on connect
        try:
            from sizing.risk import get_risk_summary
            risk = get_risk_summary()
        except Exception:
            risk = {}

        await ws_manager.send_to(websocket, {
            "type": "portfolio",
            "ts": _now_iso(),
            "payload": state.get_portfolio_payload(),
        })
        await ws_manager.send_to(websocket, {
            "type": "positions",
            "ts": _now_iso(),
            "payload": state.get_positions_json(),
        })
        await ws_manager.send_to(websocket, {
            "type": "signals",
            "ts": _now_iso(),
            "payload": state.get_signals_json(),
        })
        await ws_manager.send_to(websocket, {
            "type": "risk",
            "ts": _now_iso(),
            "payload": risk,
        })
        await ws_manager.send_to(websocket, {
            "type": "strategies",
            "ts": _now_iso(),
            "payload": state.get_strategies_json(),
        })

        try:
            while True:
                # Keep connection alive; client drives reconnect
                await websocket.receive_text()
        except WebSocketDisconnect:
            ws_manager.disconnect(websocket)

    # ── Static frontend (production build) ────────────────────────────────────
    if _FRONTEND_DIST.exists():
        # Mount assets sub-directory at /assets
        assets_dir = _FRONTEND_DIST / "assets"
        if assets_dir.exists():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

        @app.get("/{full_path:path}", include_in_schema=False)
        async def serve_spa(full_path: str):
            # Serve index.html for any non-API path (SPA client routing)
            index = _FRONTEND_DIST / "index.html"
            if index.exists():
                return FileResponse(str(index))
            return {"error": "Frontend not built. Run: cd ui/frontend && npm run build"}
    else:
        @app.get("/", include_in_schema=False)
        async def no_frontend():
            return {
                "message": "Frontend not built.",
                "instructions": "cd ui/frontend && npm install && npm run build",
                "api_docs": "/docs",
            }

    return app


def _now_iso() -> str:
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).isoformat()
