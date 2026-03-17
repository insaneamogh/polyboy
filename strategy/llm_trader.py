"""
LLM Information Trading Strategy.

Uses Claude to assess market mispricing based on world knowledge + news.

Execution:
  1. Every 30 min: fetch top 20 markets by volume
  2. Batch-assess with Claude (5 concurrent calls)
  3. Rank signals by edge * confidence
  4. Execute top 3 as TAKER market orders
  5. Stop-loss: exit if price moves 50% against entry
  6. Target: exit when price converges to 90% of model estimate
"""
from __future__ import annotations

import asyncio
import logging

from data.polymarket.gamma import get_active_markets
from signals import llm_signal
from signals.base import SignalResult
from strategy.base import BaseStrategy
from config.settings import LLM_SCAN_INTERVAL_SEC, LLM_MARKETS_PER_SCAN

log = logging.getLogger(__name__)

MAX_CONCURRENT_LLM_POSITIONS = 3
STOP_LOSS_PCT = 0.50   # exit if price moves 50% against us
TARGET_PCT = 0.90      # exit at 90% of model estimate


class LLMTraderStrategy(BaseStrategy):
    name = "llm_trader"
    scan_interval_sec = LLM_SCAN_INTERVAL_SEC

    async def scan(self) -> list[SignalResult]:
        markets = get_active_markets(limit=LLM_MARKETS_PER_SCAN, min_volume=1000)
        signals = await llm_signal.scan_markets(markets)
        log.info("[llm_trader] %d actionable signals from %d markets", len(signals), len(markets))
        return signals

    async def run(self):
        self._running = True
        log.info("[llm_trader] Strategy started (interval=%ds)", self.scan_interval_sec)
        while self._running:
            try:
                # Count current LLM positions
                open_llm = sum(
                    1 for p in self._tracker.positions.values()
                    if p.strategy == self.name
                )

                if open_llm < MAX_CONCURRENT_LLM_POSITIONS:
                    signals = await self.scan()
                    slots = MAX_CONCURRENT_LLM_POSITIONS - open_llm
                    for sig in signals[:slots]:
                        if sig.market_id not in self._tracker.positions:
                            await self.on_signal(sig)

                # Check exits on LLM positions
                for mid, pos in list(self._tracker.positions.items()):
                    if pos.strategy != self.name:
                        continue

                    price = pos.current_price
                    # Target exit: converged to model estimate
                    if price >= pos.entry_price * (1 / TARGET_PCT):
                        log.info("[llm_trader] Target hit for %s @ %.3f", mid[:10], price)
                        self._poly.sell_market(mid, pos.token_id, pos.size_usdc, self.name)
                        self._tracker.close_position(mid, price, "target")

                    # Stop-loss
                    elif price <= pos.entry_price * (1 - STOP_LOSS_PCT):
                        log.info("[llm_trader] Stop-loss hit for %s @ %.3f (%.1f%%)", mid[:10], price, pos.unrealized_pnl_pct * 100)
                        self._poly.sell_market(mid, pos.token_id, pos.size_usdc, self.name)
                        self._tracker.close_position(mid, price, "stop_loss")

            except asyncio.CancelledError:
                break
            except Exception as e:
                log.error("[llm_trader] Error: %s", e, exc_info=True)
            await asyncio.sleep(self.scan_interval_sec)
