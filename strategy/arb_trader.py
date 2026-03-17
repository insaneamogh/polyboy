"""
Arbitrage Trading Strategy.

Scans for complete-set arbitrage opportunities every 60 seconds.
Executes buy-both when YES+NO < $1.00 (guaranteed $1 at resolution).

Speed matters: arb windows are brief (avg 2.7s in 2025).
Market orders only — no patience for limit fills on arb.
"""
from __future__ import annotations

import asyncio
import logging

from data.polymarket.gamma import get_all_active_binary_markets
from signals.arbitrage import scan_markets, arb_to_signals, ArbOpportunity
from strategy.base import BaseStrategy
from config.settings import ARB_SCAN_INTERVAL_SEC, ARB_MIN_POSITION_USDC

log = logging.getLogger(__name__)


class ArbTraderStrategy(BaseStrategy):
    name = "arb_trader"
    scan_interval_sec = ARB_SCAN_INTERVAL_SEC

    async def scan(self):
        # Not used — arb_trader has its own execution flow
        return []

    async def run(self):
        self._running = True
        log.info("[arb_trader] Strategy started (interval=%ds)", self.scan_interval_sec)
        while self._running:
            try:
                markets = get_all_active_binary_markets(limit=200)
                opportunities: list[ArbOpportunity] = scan_markets(markets)

                for arb in opportunities:
                    if arb.market.id in self._tracker.positions:
                        continue  # already in this market

                    # Determine position size: enough to be profitable after gas
                    pos_usdc = max(arb.min_position_usdc, ARB_MIN_POSITION_USDC)
                    pos_usdc = min(pos_usdc, self._portfolio_usdc * 0.10)  # cap at 10%

                    if self._portfolio_usdc < pos_usdc * 2:
                        log.debug("[arb_trader] Insufficient capital for arb on %s", arb.market.id[:10])
                        continue

                    log.info("[arb_trader] Executing arb: %s (gap=%.4f, profit=%.2%%)",
                             arb.market.question[:50], arb.arb_gap, arb.net_profit_pct * 100)

                    # Execute both legs
                    yes_order = self._poly.buy_market(
                        arb.market.id, arb.market.yes_token_id,
                        pos_usdc, strategy=self.name
                    )
                    no_order = self._poly.buy_market(
                        arb.market.id + "_no", arb.market.no_token_id,
                        pos_usdc, strategy=self.name
                    )

                    if yes_order and no_order:
                        # Track as single position (will resolve to $1 each)
                        self._tracker.open_position(
                            market_id=arb.market.id,
                            token_id=arb.market.yes_token_id,
                            direction="ARB",
                            strategy=self.name,
                            entry_price=(arb.yes_price + arb.no_price) / 2,
                            size_usdc=pos_usdc * 2,
                            category="arbitrage",
                        )

            except asyncio.CancelledError:
                break
            except Exception as e:
                log.error("[arb_trader] Error: %s", e, exc_info=True)
            await asyncio.sleep(self.scan_interval_sec)
