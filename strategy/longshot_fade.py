"""
Longshot Fade Strategy.

Places MAKER limit orders on the NO side of overpriced longshot markets.

Structural edge (Becker): makers earn +1.25% excess return on NO at 80/99 price levels.
We are the maker — we post the limit and wait for an eager taker to cross.

Enhancements vs original:
  1. OFI confirmation: if OFI > OFI_SKIP_THRESHOLD against our direction, skip the trade
  2. RF model secondary signal: also includes RF-detected underpriced YES entries
  3. Expiry guard: skip markets expiring in < LONGSHOT_MIN_DAYS_TO_EXPIRY days
  4. Terminal decay applied on entry

Execution:
  1. Scan for longshot signals (price < 0.15, M(p,t) > 0.04) + RF signals
  2. Size via Kelly
  3. Place MAKER limit BUY on NO/YES token at best_bid/ask + 0.005
  4. If unfilled in 30 min: cancel and reprice
  5. Stop-loss: if position falls 40% from entry, exit
"""
from __future__ import annotations

import asyncio
import logging

from data.polymarket.gamma import get_active_markets
from signals.base import SignalResult
from signals import longshot as longshot_signal
from signals.rf_model import generate_rf_signal
from signals.order_flow import compute_ofi
from sizing.kelly import compute_sizing, adjust_for_terminal_decay
from sizing.risk import check_position_allowed, is_halted
from execution.poly_exec import PolyExec
from execution.binance_exec import BinanceExec
from execution.order_tracker import OrderTracker
from strategy.base import BaseStrategy
from config.settings import (
    LONGSHOT_SCAN_INTERVAL_SEC,
    LONGSHOT_ORDER_TIMEOUT_SEC,
    LONGSHOT_MIN_DAYS_TO_EXPIRY,
    OFI_SKIP_THRESHOLD,
)

log = logging.getLogger(__name__)


class LongshotFadeStrategy(BaseStrategy):
    name = "longshot_fade"
    scan_interval_sec = LONGSHOT_SCAN_INTERVAL_SEC

    async def scan(self) -> list[SignalResult]:
        markets = get_active_markets(limit=100, min_volume=500)

        # Filter: skip markets expiring too soon (no time for position to resolve)
        tradeable = [m for m in markets if m.days_to_expiry >= LONGSHOT_MIN_DAYS_TO_EXPIRY]

        signals: list[SignalResult] = longshot_signal.scan_markets(tradeable)

        # RF model: detect statistically underpriced YES contracts
        for m in tradeable:
            if m.yes_price < 0.20:   # only consider cheaper contracts
                rf_sig = generate_rf_signal(m)
                if rf_sig and rf_sig.is_actionable:
                    signals.append(rf_sig)

        return signals

    async def _execute_signal(self, signal: SignalResult, size_usdc: float) -> bool:
        """
        Place MAKER limit order.
        Before executing, confirm with OFI that order flow doesn't strongly contradict us.
        """
        try:
            clob = self._poly._clob
            ob = clob.get_orderbook(signal.token_id)
            ofi = compute_ofi(ob.bids, ob.asks)

            # OFI guard: skip if order flow strongly contradicts our direction
            # For NO direction: high positive OFI (buying pressure on YES) contradicts us
            # For YES direction: high negative OFI (selling pressure) contradicts us
            ofi_against = ofi if signal.direction == "NO" else -ofi
            if ofi_against > OFI_SKIP_THRESHOLD:
                log.info(
                    "[longshot_fade] OFI=%.2f strongly against %s on %s — skipping",
                    ofi, signal.direction, signal.market_id[:12],
                )
                return False

            # Place limit inside the spread for maker rebate
            if signal.direction == "NO":
                # Buy NO at slightly below mid (inside spread)
                maker_price = ob.midprice - 0.005
            else:
                # Buy YES at slightly above mid for better fill probability
                maker_price = ob.midprice + 0.005
            maker_price = round(max(0.01, min(0.99, maker_price)), 2)

        except Exception:
            maker_price = round(signal.market_price, 2)
            ofi = 0.0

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
            log.info(
                "[longshot_fade] Limit placed: %s %s @ %.3f $%.2f (ofi=%.2f)",
                signal.direction, signal.market_id[:12], maker_price, size_usdc, ofi,
            )
            return True
        return False

    async def run(self):
        self._running = True
        log.info("[longshot_fade] Strategy started")
        while self._running:
            try:
                # Cancel stale unfilled limit orders first
                self._poly.cancel_stale_orders(LONGSHOT_ORDER_TIMEOUT_SEC)

                signals = await self.scan()
                for sig in sorted(signals, key=lambda s: abs(s.edge) * s.confidence, reverse=True):
                    if sig.market_id in self._tracker.positions:
                        continue
                    await self.on_signal(sig)

                # Stop-loss and expiry monitor on existing positions
                for mid, pos in list(self._tracker.positions.items()):
                    if pos.strategy != self.name:
                        continue

                    # Stop-loss: -40% from entry
                    if pos.unrealized_pnl_pct < -0.40:
                        log.info(
                            "[longshot_fade] Stop-loss hit for %s (pnl=%.1f%%)",
                            mid[:12], pos.unrealized_pnl_pct * 100,
                        )
                        self._poly.sell_market(mid, pos.token_id, pos.size_usdc, strategy=self.name)
                        self._tracker.close_position(mid, pos.current_price, "stop_loss")
                        continue

                    # Expiry: close if < 6 hours to resolution
                    if 0 < pos.days_initial and pos.current_price > 0:
                        try:
                            from data.polymarket.gamma import get_market_by_id
                            mkt = get_market_by_id(mid)
                            if mkt and mkt.days_to_expiry < 0.25:  # < 6 hours
                                log.info(
                                    "[longshot_fade] Expiry close for %s (%.2f days left)",
                                    mid[:12], mkt.days_to_expiry,
                                )
                                self._poly.sell_market(mid, pos.token_id, pos.size_usdc, self.name)
                                self._tracker.close_position(mid, pos.current_price, "expiry")
                        except Exception:
                            pass

            except asyncio.CancelledError:
                break
            except Exception as e:
                log.error("[longshot_fade] Error: %s", e, exc_info=True)
            await asyncio.sleep(self.scan_interval_sec)
