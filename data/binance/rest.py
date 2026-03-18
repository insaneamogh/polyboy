"""
Binance REST client via ccxt.
Provides OHLCV, ticker, and account balance.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Optional

import ccxt

from config.settings import BINANCE_API_KEY, BINANCE_SECRET, BINANCE_TESTNET

log = logging.getLogger(__name__)


@dataclass
class Ticker:
    symbol: str
    price: float
    volume_24h: float
    change_24h_pct: float   # percentage


@dataclass
class OHLCV:
    timestamp: int
    open: float
    high: float
    low: float
    close: float
    volume: float


class BinanceREST:
    def __init__(self):
        params: dict = {
            "apiKey": BINANCE_API_KEY,
            "secret": BINANCE_SECRET,
            "enableRateLimit": True,
        }
        futures_params = {
            "apiKey": BINANCE_API_KEY,
            "secret": BINANCE_SECRET,
            "enableRateLimit": True,
        }
        if BINANCE_TESTNET:
            # Testnet: use binanceusdm sandbox for both spot-like queries and futures
            self._exchange = ccxt.binanceusdm({**params, "options": {"defaultType": "future"}})
            self._exchange.set_sandbox_mode(True)
            # Separate testnet futures client for hedging
            self._futures = ccxt.binanceusdm(futures_params)
            self._futures.set_sandbox_mode(True)
            log.info("Binance running in TESTNET mode (sandbox)")
        else:
            self._exchange = ccxt.binance(params)
            self._futures = ccxt.binanceusdm(futures_params)

        log.info("Binance REST client initialized (testnet=%s)", BINANCE_TESTNET)

    def get_ticker(self, symbol: str) -> Optional[Ticker]:
        try:
            t = self._exchange.fetch_ticker(symbol)
            return Ticker(
                symbol=symbol,
                price=float(t["last"]),
                volume_24h=float(t["quoteVolume"] or 0),
                change_24h_pct=float(t["percentage"] or 0),
            )
        except Exception as e:
            log.error("get_ticker(%s) failed: %s", symbol, e)
            return None

    def get_ohlcv(self, symbol: str, timeframe: str = "1m", limit: int = 100) -> list[OHLCV]:
        """
        timeframe: '1m', '5m', '15m', '1h', '4h', '1d'
        """
        try:
            raw = self._exchange.fetch_ohlcv(symbol, timeframe=timeframe, limit=limit)
            return [OHLCV(*row) for row in raw]
        except Exception as e:
            log.error("get_ohlcv(%s, %s) failed: %s", symbol, timeframe, e)
            return []

    def get_prices(self, symbols: list[str]) -> dict[str, float]:
        """Batch fetch current prices for multiple symbols."""
        prices = {}
        for sym in symbols:
            t = self.get_ticker(sym)
            if t:
                prices[sym] = t.price
        return prices

    def get_account_balance(self) -> dict[str, float]:
        """Returns dict of {asset: free_balance}."""
        try:
            balance = self._exchange.fetch_balance()
            return {k: float(v) for k, v in balance["free"].items() if float(v) > 0}
        except Exception as e:
            log.error("get_account_balance failed: %s", e)
            return {}

    def get_futures_balance(self) -> dict[str, float]:
        try:
            bal = self._futures.fetch_balance()
            return {k: float(v) for k, v in bal["free"].items() if float(v) > 0}
        except Exception as e:
            log.error("get_futures_balance failed: %s", e)
            return {}

    def get_rolling_return(self, symbol: str, window_minutes: int = 30) -> Optional[float]:
        """
        Compute rolling return over the last `window_minutes` minutes.
        Returns: float (e.g. 0.035 = +3.5%)
        """
        candles = self.get_ohlcv(symbol, timeframe="1m", limit=window_minutes + 1)
        if len(candles) < window_minutes + 1:
            return None
        price_start = candles[0].close
        price_now = candles[-1].close
        if price_start <= 0:
            return None
        return (price_now - price_start) / price_start
