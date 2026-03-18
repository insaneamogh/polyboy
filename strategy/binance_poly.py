"""
Binance-Correlated Polymarket Trading Strategy.

Logic:
1. Track BTC/ETH/SOL 30-min rolling returns from Binance
2. When a large move is detected, search for related Polymarket crypto markets
3. If Polymarket hasn't repriced yet (lag > threshold): trade the lag
4. Optionally: hedge with Binance futures to isolate mispricing (delta-neutral)

Delta-neutral hedge example:
  We buy "BTC > $90K by month end" (YES token)
  We short BTC/USDT futures (size proportional to contract delta)
  → We earn the mispricing edge regardless of BTC direction
"""
from __future__ import annotations

import asyncio
import logging

from data.polymarket.gamma import get_crypto_markets
from data.binance.rest import BinanceREST
from signals.binance_corr import match_market_to_symbol, generate_binance_signal
from strategy.base import BaseStrategy
from config.settings import (
    BINANCE_SYMBOLS,
    BINANCE_SCAN_INTERVAL_SEC,
    BINANCE_RETURN_WINDOW_MIN,
    BINANCE_HEDGE_FRACTION,
)

log = logging.getLogger(__name__)


class BinancePolyStrategy(BaseStrategy):
    name = "binance_poly"
    scan_interval_sec = BINANCE_SCAN_INTERVAL_SEC

    def __init__(self, *args, binance_rest: BinanceREST, **kwargs):
        super().__init__(*args, **kwargs)
        self._binance_rest = binance_rest
        self._price_cache: dict[str, float] = {}   # symbol → latest price

    async def scan(self):
        return []   # uses custom run loop

    async def run(self):
        self._running = True
        log.info("[binance_poly] Strategy started (interval=%ds)", self.scan_interval_sec)
        while self._running:
            try:
                # 1. Get Binance 30m returns
                returns = {}
                prices = {}
                for symbol in BINANCE_SYMBOLS:
                    ret = self._binance_rest.get_rolling_return(symbol, BINANCE_RETURN_WINDOW_MIN)
                    if ret is not None:
                        returns[symbol] = ret
                    t = self._binance_rest.get_ticker(symbol)
                    if t:
                        prices[symbol] = t.price

                # 2. Find relevant Polymarket crypto markets
                crypto_markets = get_crypto_markets(limit=30)

                for market in crypto_markets:
                    if market.id in self._tracker.positions:
                        continue

                    match = match_market_to_symbol(market)
                    if not match:
                        continue

                    symbol_return = returns.get(match.symbol)
                    symbol_price = prices.get(match.symbol)
                    if symbol_return is None or symbol_price is None:
                        continue

                    signal = generate_binance_signal(match, symbol_return, symbol_price)
                    if signal and signal.is_actionable:
                        log.info("[binance_poly] Signal: %s | %s", market.question[:50], signal)
                        success = await self.on_signal(signal)

                        # Optional delta-neutral Binance hedge
                        if success and match.symbol in prices:
                            await self._open_hedge(signal, match.symbol, prices[match.symbol])

                # Check exit conditions for Binance-correlated positions
                for mid, pos in list(self._tracker.positions.items()):
                    if pos.strategy != self.name:
                        continue
                    # Exit when price has moved 30% toward target
                    target = pos.entry_price * 1.30
                    if pos.current_price >= target:
                        log.info("[binance_poly] Target hit for %s", mid[:10])
                        self._poly.sell_market(mid, pos.token_id, pos.size_usdc, self.name)
                        if pos.hedge_symbol and pos.hedge_size > 0:
                            # Unwind the correct futures side
                            if pos.hedge_side == "SHORT":
                                self._binance.close_futures_short(pos.hedge_symbol, pos.hedge_size)
                            else:
                                self._binance.close_futures_long(pos.hedge_symbol, pos.hedge_size)
                        self._tracker.close_position(mid, pos.current_price, "target")

            except asyncio.CancelledError:
                break
            except Exception as e:
                log.error("[binance_poly] Error: %s", e, exc_info=True)
            await asyncio.sleep(self.scan_interval_sec)

    async def _open_hedge(self, signal, symbol: str, spot_price: float):
        """Open delta-neutral futures hedge proportional to position size."""
        pos = self._tracker.positions.get(signal.market_id)
        if not pos:
            return

        # Hedge notional = BINANCE_HEDGE_FRACTION of position size (partial delta hedge for binary)
        hedge_notional = pos.size_usdc * BINANCE_HEDGE_FRACTION
        qty = hedge_notional / spot_price

        if qty < 0.001:
            return

        # Delta-neutral futures hedge:
        # YES position (BTC above X): we profit if BTC goes up → short futures to neutralize
        # NO position  (BTC above X): we profit if BTC goes down → long futures to neutralize
        if signal.direction == "YES":
            result = self._binance.short_futures(symbol, qty, leverage=1)
            pos.hedge_side = "SHORT"
        else:
            result = self._binance.long_futures(symbol, qty, leverage=1)
            pos.hedge_side = "LONG"

        if result:
            pos.hedge_symbol = symbol
            pos.hedge_size = qty

        log.info("[binance_poly] Hedge: %s %s %.6f (notional=$%.2f)", pos.hedge_side, symbol, qty, hedge_notional)
