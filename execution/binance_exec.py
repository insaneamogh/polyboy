"""
Binance order execution for spot + futures delta hedging.
"""
from __future__ import annotations

import logging
from typing import Optional

import ccxt

from data.binance.rest import BinanceREST
from config.settings import BINANCE_API_KEY, BINANCE_SECRET, BINANCE_TESTNET, PAPER_TRADING

log = logging.getLogger(__name__)


class BinanceExec:
    def __init__(self, rest: BinanceREST):
        self._rest = rest
        self._exchange = rest._exchange
        try:
            self._futures = rest._futures
        except AttributeError:
            # testnet mode doesn't have separate futures
            self._futures = None

    def _log_paper(self, action: str, symbol: str, side: str, qty: float, price: float = 0):
        log.info("[PAPER] BINANCE %s %s %s qty=%.6f price=%.2f", action, side, symbol, qty, price)

    def buy_spot(
        self,
        symbol: str,
        quantity: float,
    ) -> Optional[dict]:
        """Buy spot market order."""
        if PAPER_TRADING:
            self._log_paper("SPOT", symbol, "BUY", quantity)
            return {"status": "paper", "symbol": symbol, "side": "BUY", "qty": quantity}
        try:
            order = self._exchange.create_market_buy_order(symbol, quantity)
            log.info("BINANCE BUY SPOT %s qty=%.6f", symbol, quantity)
            return order
        except Exception as e:
            log.error("buy_spot %s failed: %s", symbol, e)
            return None

    def sell_spot(
        self,
        symbol: str,
        quantity: float,
    ) -> Optional[dict]:
        """Sell spot market order."""
        if PAPER_TRADING:
            self._log_paper("SPOT", symbol, "SELL", quantity)
            return {"status": "paper", "symbol": symbol, "side": "SELL", "qty": quantity}
        try:
            order = self._exchange.create_market_sell_order(symbol, quantity)
            log.info("BINANCE SELL SPOT %s qty=%.6f", symbol, quantity)
            return order
        except Exception as e:
            log.error("sell_spot %s failed: %s", symbol, e)
            return None

    def short_futures(
        self,
        symbol: str,
        quantity: float,
        leverage: int = 1,
    ) -> Optional[dict]:
        """
        Open short futures position for delta hedging.
        leverage=1 means fully hedged (1x).
        """
        if not self._futures:
            log.warning("Futures client not available, skipping hedge")
            return None
        if PAPER_TRADING:
            self._log_paper("FUTURES SHORT", symbol, "SELL", quantity)
            return {"status": "paper", "symbol": symbol, "side": "SELL", "qty": quantity}
        try:
            self._futures.set_leverage(leverage, symbol.replace("/", ""))
            order = self._futures.create_market_sell_order(
                symbol, quantity, params={"reduceOnly": False}
            )
            log.info("BINANCE SHORT FUTURES %s qty=%.6f lev=%dx", symbol, quantity, leverage)
            return order
        except Exception as e:
            log.error("short_futures %s failed: %s", symbol, e)
            return None

    def close_futures_short(self, symbol: str, quantity: float) -> Optional[dict]:
        """Close an existing short futures position."""
        if not self._futures:
            return None
        if PAPER_TRADING:
            self._log_paper("CLOSE FUTURES", symbol, "BUY", quantity)
            return {"status": "paper"}
        try:
            order = self._futures.create_market_buy_order(
                symbol, quantity, params={"reduceOnly": True}
            )
            log.info("BINANCE CLOSE FUTURES %s qty=%.6f", symbol, quantity)
            return order
        except Exception as e:
            log.error("close_futures_short %s failed: %s", symbol, e)
            return None

    def cancel_all_orders(self, symbol: str) -> bool:
        if PAPER_TRADING:
            return True
        try:
            self._exchange.cancel_all_orders(symbol)
            return True
        except Exception as e:
            log.error("cancel_all_orders %s failed: %s", symbol, e)
            return False

    def get_position(self, symbol: str) -> Optional[dict]:
        """Get current futures position for a symbol."""
        if not self._futures:
            return None
        try:
            positions = self._futures.fetch_positions([symbol.replace("/", "")])
            for p in positions:
                if p["symbol"] == symbol.replace("/USDT", "") + "/USDT:USDT":
                    return p
        except Exception as e:
            log.error("get_position %s failed: %s", symbol, e)
        return None
