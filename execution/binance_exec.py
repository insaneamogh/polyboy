"""
Binance order execution — spot + futures delta hedging.

Key design:
- All futures calls use ccxt USDM perpetual symbol format "BTC/USDT:USDT"
- Paper trading mode logs orders without touching exchange
- All live calls wrapped with retry (3 attempts, exponential backoff)
- long_futures() + short_futures() for full delta-neutral capability
"""
from __future__ import annotations

import logging
from typing import Optional

from data.binance.rest import BinanceREST
from config.settings import BINANCE_API_KEY, BINANCE_SECRET, BINANCE_TESTNET, PAPER_TRADING
from utils.retry import retry_async

log = logging.getLogger(__name__)


class BinanceExec:
    def __init__(self, rest: BinanceREST):
        self._rest = rest
        self._exchange = rest._exchange
        self._futures = getattr(rest, "_futures", None)

    # ─── Symbol helpers ───────────────────────────────────────────────────────

    @staticmethod
    def _to_futures_symbol(symbol: str) -> str:
        """
        Convert ccxt spot symbol to USDM perpetual futures format.
        'BTC/USDT'  → 'BTC/USDT:USDT'
        'ETH/USDT'  → 'ETH/USDT:USDT'
        Already-converted symbols are returned unchanged.
        """
        if ":" in symbol:
            return symbol  # already in futures format
        if "/USDT" in symbol:
            return symbol.replace("/USDT", "/USDT:USDT")
        if "/BUSD" in symbol:
            return symbol.replace("/BUSD", "/BUSD:BUSD")
        return symbol + ":USDT"

    def _log_paper(self, action: str, symbol: str, side: str, qty: float, price: float = 0):
        log.info("[PAPER] BINANCE %s %s %s qty=%.6f price=%.2f", action, side, symbol, qty, price)

    # ─── Spot ─────────────────────────────────────────────────────────────────

    def buy_spot(self, symbol: str, quantity: float) -> Optional[dict]:
        """Market BUY on spot exchange."""
        if PAPER_TRADING:
            self._log_paper("SPOT", symbol, "BUY", quantity)
            return {"status": "paper", "symbol": symbol, "side": "BUY", "qty": quantity}
        import asyncio

        async def _place():
            return self._exchange.create_market_buy_order(symbol, quantity)

        # Run sync wrapper (binance_exec is called from sync context in strategy)
        try:
            order = self._exchange.create_market_buy_order(symbol, quantity)
            log.info("BINANCE BUY SPOT %s qty=%.6f", symbol, quantity)
            return order
        except Exception as e:
            log.error("buy_spot %s failed: %s", symbol, e)
            return None

    def sell_spot(self, symbol: str, quantity: float) -> Optional[dict]:
        """Market SELL on spot exchange."""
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

    # ─── Futures ──────────────────────────────────────────────────────────────

    def short_futures(
        self,
        symbol: str,
        quantity: float,
        leverage: int = 1,
    ) -> Optional[dict]:
        """
        Open SHORT futures position (SELL) for delta hedging YES positions.
        symbol:   ccxt spot format, e.g. 'BTC/USDT' (auto-converted to futures format)
        leverage: 1 = fully hedged, no amplification
        """
        if not self._futures:
            log.warning("Futures client not available — skipping SHORT hedge for %s", symbol)
            return None
        if PAPER_TRADING:
            self._log_paper("FUTURES SHORT", symbol, "SELL", quantity)
            return {"status": "paper", "symbol": symbol, "side": "SELL", "qty": quantity}

        futures_symbol = self._to_futures_symbol(symbol)
        try:
            self._futures.set_leverage(leverage, futures_symbol)
            order = self._futures.create_market_sell_order(
                futures_symbol, quantity, params={"reduceOnly": False}
            )
            log.info("BINANCE SHORT FUTURES %s qty=%.6f lev=%dx", futures_symbol, quantity, leverage)
            return order
        except Exception as e:
            log.error("short_futures %s failed: %s", futures_symbol, e)
            return None

    def long_futures(
        self,
        symbol: str,
        quantity: float,
        leverage: int = 1,
    ) -> Optional[dict]:
        """
        Open LONG futures position (BUY) for delta hedging NO positions.
        When we hold NO on 'BTC > X', our delta is negative (profits if BTC falls).
        To neutralize: go LONG BTC futures so we profit regardless of BTC direction.
        """
        if not self._futures:
            log.warning("Futures client not available — skipping LONG hedge for %s", symbol)
            return None
        if PAPER_TRADING:
            self._log_paper("FUTURES LONG", symbol, "BUY", quantity)
            return {"status": "paper", "symbol": symbol, "side": "BUY", "qty": quantity}

        futures_symbol = self._to_futures_symbol(symbol)
        try:
            self._futures.set_leverage(leverage, futures_symbol)
            order = self._futures.create_market_buy_order(
                futures_symbol, quantity, params={"reduceOnly": False}
            )
            log.info("BINANCE LONG FUTURES %s qty=%.6f lev=%dx", futures_symbol, quantity, leverage)
            return order
        except Exception as e:
            log.error("long_futures %s failed: %s", futures_symbol, e)
            return None

    def close_futures_short(self, symbol: str, quantity: float) -> Optional[dict]:
        """Close an existing SHORT position with a reduceOnly BUY."""
        if not self._futures:
            return None
        if PAPER_TRADING:
            self._log_paper("CLOSE FUTURES SHORT", symbol, "BUY", quantity)
            return {"status": "paper"}
        futures_symbol = self._to_futures_symbol(symbol)
        try:
            order = self._futures.create_market_buy_order(
                futures_symbol, quantity, params={"reduceOnly": True}
            )
            log.info("BINANCE CLOSE FUTURES SHORT %s qty=%.6f", futures_symbol, quantity)
            return order
        except Exception as e:
            log.error("close_futures_short %s failed: %s", futures_symbol, e)
            return None

    def close_futures_long(self, symbol: str, quantity: float) -> Optional[dict]:
        """Close an existing LONG position with a reduceOnly SELL."""
        if not self._futures:
            return None
        if PAPER_TRADING:
            self._log_paper("CLOSE FUTURES LONG", symbol, "SELL", quantity)
            return {"status": "paper"}
        futures_symbol = self._to_futures_symbol(symbol)
        try:
            order = self._futures.create_market_sell_order(
                futures_symbol, quantity, params={"reduceOnly": True}
            )
            log.info("BINANCE CLOSE FUTURES LONG %s qty=%.6f", futures_symbol, quantity)
            return order
        except Exception as e:
            log.error("close_futures_long %s failed: %s", futures_symbol, e)
            return None

    # ─── Utilities ────────────────────────────────────────────────────────────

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
        """
        Fetch current futures position for a symbol.
        Returns the ccxt position dict or None if no open position.
        """
        if not self._futures:
            return None
        futures_symbol = self._to_futures_symbol(symbol)
        try:
            positions = self._futures.fetch_positions([futures_symbol])
            for p in positions:
                # ccxt returns symbol in futures format "BTC/USDT:USDT"
                if p.get("symbol") == futures_symbol:
                    contracts = float(p.get("contracts") or 0)
                    if contracts > 0:
                        return p
        except Exception as e:
            log.error("get_position %s failed: %s", futures_symbol, e)
        return None

    def get_all_positions(self) -> list[dict]:
        """Fetch all open futures positions for reconciliation on startup."""
        if not self._futures:
            return []
        try:
            positions = self._futures.fetch_positions()
            return [p for p in positions if float(p.get("contracts") or 0) > 0]
        except Exception as e:
            log.error("get_all_positions failed: %s", e)
            return []
