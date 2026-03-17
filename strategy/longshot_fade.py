"""
Longshot Fade Strategy.

Places MAKER limit orders on the NO side of overpriced longshot markets.

Structural edge (Becker): makers earn +1.25% excess return on NO at 80/99 price levels.
We are the maker — we post the limit and wait for an eager taker to cross.

Execution:
  1. Scan for longshot signals (price < 0.15, M(p,t) > 0.04)
  2. Size via Kelly
  3. Place MAKER limit BUY on NO token at best_bid + 0.005 (just inside spread)
  4. If unfilled in 30 min: cancel and reprice
  5. Stop-loss: if NO token falls 40% from entry, exit
"""
from __future__ import annotations

import asyncio
import logging

from data.polymarket.gamma import get_active_markets
from signals.base import SignalResult
from signals import longshot as longshot_signal
from sizing.kelly import compute_sizing, adjust_for_terminal_decay
from sizing.risk import check_position_allowed, is_halted
from execution.poly_exec import PolyExec
from execution.binance_exec import BinanceExec
from execution.order_tracker import OrderTracker
from strategy.base import BaseStrategy
from config.settings import LONGSHOT_SCAN_INTERVAL_SEC, LONGSHOT_ORDER_TIMEOUT_SEC

log = logging.getLogger(__name__)


class LongshotFadeStrategy(BaseStrategy):
    name = "longshot_fade"
    scan_interval_sec = LONGSHOT_SCAN_INTERVAL_SEC

    async def scan(self) -> list[SignalResult]:
        markets = get_active_markets(limit=100, min_volume=500)
        return longshot_signal.scan_markets(markets)

    async def _execute_signal(self, signal: SignalResult, size_usdc: float) -> bool:
        """Place MAKER limit order on NO side."""
        # For NO direction: signal.token_id is already the NO token
        # Price NO tokens at: best_bid + 0.005 (inside spread to be maker)
        from data.polymarket.clob import PolymarketCLOB
        try:
            clob = self._poly._clob
            ob = clob.get_orderbook(signal.token_id)
            maker_price = ob.midprice - 0.005  # slightly below mid to attract fills
            maker_price = max(0.01, min(0.99, maker_price))
        except Exception:
            maker_price = signal.market_price

        order = self._poly.buy_limit(
            market_id=signal.market_id,
            token_id=signal.token_id,
            price=maker_price,
            size_usdc=size_usdc,
            strategy=self.name,
        )
        if order:
            self._tracker.open_position(
                market_id=signal.market_id,
                token_id=signal.token_id,
                direction=signal.direction,
                strategy=self.name,
                entry_price=maker_price,
                size_usdc=size_usdc,
                category="longshot",
            )
            return True
        return False

    async def run(self):
        self._running = True
        log.info("[longshot_fade] Strategy started")
        while self._running:
            try:
                # Cancel stale orders
                self._poly.cancel_stale_orders(LONGSHOT_ORDER_TIMEOUT_SEC)

                signals = await self.scan()
                for sig in sorted(signals, key=lambda s: abs(s.edge) * s.confidence, reverse=True):
                    # Don't open if already have a position in this market
                    if sig.market_id in self._tracker.positions:
                        continue
                    await self.on_signal(sig)

                # Check stop-losses on existing positions
                for mid, pos in list(self._tracker.positions.items()):
                    if pos.strategy != self.name:
                        continue
                    if pos.unrealized_pnl_pct < -0.40:
                        log.info("[longshot_fade] Stop-loss hit for %s (pnl=%.1f%%)", mid[:10], pos.unrealized_pnl_pct * 100)
                        self._poly.sell_market(mid, pos.token_id, pos.size_usdc, strategy=self.name)
                        self._tracker.close_position(mid, pos.current_price, "stop_loss")

            except asyncio.CancelledError:
                break
            except Exception as e:
                log.error("[longshot_fade] Error: %s", e, exc_info=True)
            await asyncio.sleep(self.scan_interval_sec)
