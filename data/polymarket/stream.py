"""
Polymarket CLOB WebSocket stream.
Subscribes to live orderbook snapshots + deltas and maintains in-memory L2 books.

Channel: "market" → orderbook updates for subscribed token_ids
Emits OrderBookUpdate events to registered callbacks.
"""
from __future__ import annotations

import asyncio
import json
import logging
from dataclasses import dataclass
from typing import Callable

import websockets

from config.settings import POLY_WS_HOST

log = logging.getLogger(__name__)


@dataclass
class OrderBookUpdate:
    token_id: str
    bids: list[tuple[float, float]]   # [(price, size), ...] sorted desc
    asks: list[tuple[float, float]]   # [(price, size), ...] sorted asc
    midprice: float
    spread: float


class PolymarketStream:
    """
    Maintains live L2 orderbooks for subscribed token_ids.
    Call subscribe(token_ids) then start() to begin streaming.
    Register callbacks via on_update(callback).
    """

    def __init__(self):
        self._subscriptions: set[str] = set()
        self._books: dict[str, dict] = {}    # token_id → {"bids": {price: size}, "asks": {...}}
        self._callbacks: list[Callable[[OrderBookUpdate], None]] = []
        self._ws = None
        self._running = False

    def subscribe(self, token_ids: list[str]):
        self._subscriptions.update(token_ids)
        for tid in token_ids:
            if tid not in self._books:
                self._books[tid] = {"bids": {}, "asks": {}}

    def on_update(self, callback: Callable[[OrderBookUpdate], None]):
        self._callbacks.append(callback)

    def _apply_delta(self, token_id: str, side: str, changes: list[dict]):
        """Apply orderbook delta: size=0 means remove price level."""
        book = self._books.setdefault(token_id, {"bids": {}, "asks": {}})
        side_key = "bids" if side == "buy" else "asks"
        for change in changes:
            price = float(change["price"])
            size = float(change["size"])
            if size == 0:
                book[side_key].pop(price, None)
            else:
                book[side_key][price] = size

    def _build_update(self, token_id: str) -> OrderBookUpdate:
        book = self._books[token_id]
        bids = sorted(book["bids"].items(), key=lambda x: x[0], reverse=True)
        asks = sorted(book["asks"].items(), key=lambda x: x[0])
        best_bid = bids[0][0] if bids else 0.0
        best_ask = asks[0][0] if asks else 1.0
        mid = (best_bid + best_ask) / 2
        spread = best_ask - best_bid
        return OrderBookUpdate(
            token_id=token_id,
            bids=bids,
            asks=asks,
            midprice=mid,
            spread=spread,
        )

    def _emit(self, update: OrderBookUpdate):
        for cb in self._callbacks:
            try:
                cb(update)
            except Exception as e:
                log.error("Callback error: %s", e)

    async def start(self):
        """Connect and stream. Reconnects automatically on disconnect."""
        self._running = True
        while self._running:
            try:
                await self._connect_and_stream()
            except asyncio.CancelledError:
                break
            except Exception as e:
                log.error("WebSocket error, reconnecting in 5s: %s", e)
                await asyncio.sleep(5)

    async def _connect_and_stream(self):
        async with websockets.connect(POLY_WS_HOST, ping_interval=20) as ws:
            self._ws = ws
            log.info("Polymarket WS connected")

            # Subscribe to market channel for all token_ids
            sub_msg = {
                "type": "subscribe",
                "channel": "market",
                "assets_ids": list(self._subscriptions),
            }
            await ws.send(json.dumps(sub_msg))

            async for raw in ws:
                msg = json.loads(raw)
                msg_type = msg.get("type")

                if msg_type == "snapshot":
                    token_id = msg.get("asset_id", "")
                    if token_id not in self._books:
                        continue
                    self._books[token_id] = {"bids": {}, "asks": {}}
                    for bid in msg.get("bids", []):
                        self._apply_delta(token_id, "buy", [bid])
                    for ask in msg.get("asks", []):
                        self._apply_delta(token_id, "sell", [ask])
                    self._emit(self._build_update(token_id))

                elif msg_type == "price_change":
                    for change in msg.get("changes", []):
                        token_id = change.get("asset_id", "")
                        if token_id not in self._books:
                            continue
                        side = change.get("side", "")
                        self._apply_delta(token_id, side, [change])
                        self._emit(self._build_update(token_id))

    def stop(self):
        self._running = False
