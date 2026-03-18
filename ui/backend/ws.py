"""
WebSocket connection manager + 1-second broadcast loop.

All connected clients receive a unified JSON envelope every second:
  {"type": "portfolio" | "positions" | "signals" | "risk" | "heartbeat", "ts": "...", "payload": {...}}
"""
from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime, timezone
from typing import Set

from fastapi import WebSocket

log = logging.getLogger(__name__)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class ConnectionManager:
    """Manages all active WebSocket connections."""

    def __init__(self):
        self.active: Set[WebSocket] = set()

    async def connect(self, ws: WebSocket):
        await ws.accept()
        self.active.add(ws)
        log.info("WS client connected (%d total)", len(self.active))

    def disconnect(self, ws: WebSocket):
        self.active.discard(ws)
        log.info("WS client disconnected (%d total)", len(self.active))

    async def broadcast(self, message: dict):
        if not self.active:
            return
        data = json.dumps(message, default=str)
        dead: list[WebSocket] = []
        for ws in list(self.active):
            try:
                await ws.send_text(data)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.active.discard(ws)

    async def send_to(self, ws: WebSocket, message: dict):
        try:
            await ws.send_text(json.dumps(message, default=str))
        except Exception:
            self.active.discard(ws)


# ─── Broadcast loop ───────────────────────────────────────────────────────────

async def broadcast_loop(state, manager: ConnectionManager):
    """
    Runs as asyncio.create_task in main.py.
    Pushes portfolio + positions + risk updates every second,
    signals every 5 seconds (less spammy).
    """
    from sizing.risk import get_risk_summary

    tick = 0
    while True:
        try:
            ts = _now_iso()

            # Every tick: portfolio + positions
            await manager.broadcast({
                "type": "portfolio",
                "ts": ts,
                "payload": state.get_portfolio_payload(),
            })
            await manager.broadcast({
                "type": "positions",
                "ts": ts,
                "payload": state.get_positions_json(),
            })

            # Every 5 ticks: signals + risk
            if tick % 5 == 0:
                await manager.broadcast({
                    "type": "signals",
                    "ts": ts,
                    "payload": state.get_signals_json(),
                })
                try:
                    risk = get_risk_summary()
                except Exception:
                    risk = {}
                await manager.broadcast({
                    "type": "risk",
                    "ts": ts,
                    "payload": risk,
                })

            # Heartbeat every 10 ticks
            if tick % 10 == 0:
                await manager.broadcast({
                    "type": "heartbeat",
                    "ts": ts,
                    "payload": {"uptime_ticks": tick},
                })

        except Exception as exc:
            log.warning("broadcast_loop error: %s", exc)

        tick += 1
        await asyncio.sleep(1)


# ─── Equity recorder ──────────────────────────────────────────────────────────

async def equity_recorder(state):
    """
    Appends one EquityPoint per minute to state.equity_history.
    Caps at 1440 entries (24h rolling window).
    Runs as asyncio.create_task in main.py.
    """
    from ui.backend.state import EquityPoint

    while True:
        try:
            value = state.get_portfolio()
            state.equity_history.append(EquityPoint(ts=_now_iso(), value=value))
            if len(state.equity_history) > 1440:
                state.equity_history.pop(0)
        except Exception as exc:
            log.warning("equity_recorder error: %s", exc)
        await asyncio.sleep(60)
