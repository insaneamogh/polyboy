"""
Binance WebSocket kline stream.
Subscribes to 1m candles for BTC/ETH/SOL and emits PriceUpdate events.
"""
from __future__ import annotations

import asyncio
import json
import logging
from dataclasses import dataclass
from typing import Callable

import websockets

log = logging.getLogger(__name__)

BINANCE_WS_BASE = "wss://stream.binance.com:9443/stream"


@dataclass
class PriceUpdate:
    symbol: str        # e.g. "BTC/USDT"
    price: float
    volume: float
    timestamp: int     # ms


class BinanceStream:
    """
    Streams real-time 1m klines for a set of symbols.
    """

    def __init__(self, symbols: list[str]):
        # Convert "BTC/USDT" → "btcusdt@kline_1m"
        self._symbols = symbols
        self._streams = [
            s.replace("/", "").lower() + "@kline_1m"
            for s in symbols
        ]
        self._callbacks: list[Callable[[PriceUpdate], None]] = []
        self._latest: dict[str, float] = {}
        self._running = False

    def on_update(self, callback: Callable[[PriceUpdate], None]):
        self._callbacks.append(callback)

    def get_latest_price(self, symbol: str) -> float:
        return self._latest.get(symbol, 0.0)

    def _emit(self, update: PriceUpdate):
        self._latest[update.symbol] = update.price
        for cb in self._callbacks:
            try:
                cb(update)
            except Exception as e:
                log.error("Binance stream callback error: %s", e)

    async def start(self):
        self._running = True
        while self._running:
            try:
                await self._connect()
            except asyncio.CancelledError:
                break
            except Exception as e:
                log.error("Binance WS error, reconnecting in 5s: %s", e)
                await asyncio.sleep(5)

    async def _connect(self):
        streams_param = "/".join(self._streams)
        url = f"{BINANCE_WS_BASE}?streams={streams_param}"
        async with websockets.connect(url, ping_interval=20) as ws:
            log.info("Binance WS connected (%d symbols)", len(self._symbols))
            async for raw in ws:
                msg = json.loads(raw)
                data = msg.get("data", {})
                if data.get("e") != "kline":
                    continue
                k = data.get("k", {})
                raw_sym = data.get("s", "")    # e.g. "BTCUSDT"
                # Map back to standard format
                symbol = self._raw_to_symbol(raw_sym)
                if not symbol:
                    continue
                update = PriceUpdate(
                    symbol=symbol,
                    price=float(k.get("c", 0)),     # close price
                    volume=float(k.get("v", 0)),
                    timestamp=int(data.get("T", 0)),
                )
                self._emit(update)

    def _raw_to_symbol(self, raw: str) -> str:
        """BTCUSDT → BTC/USDT"""
        for sym in self._symbols:
            if sym.replace("/", "") == raw:
                return sym
        return ""

    def stop(self):
        self._running = False
