"""Strategy base class and shared interface."""
from __future__ import annotations

import asyncio
import logging
from abc import ABC, abstractmethod
from typing import Optional

from signals.base import SignalResult
from execution.order_tracker import OrderTracker
from execution.poly_exec import PolyExec
from execution.binance_exec import BinanceExec
from sizing.kelly import compute_sizing
from sizing.risk import check_position_allowed, is_halted, adjust_for_terminal_decay
from data.polymarket.gamma import Market

log = logging.getLogger(__name__)


class BaseStrategy(ABC):
    """
    All strategies inherit from this. Subclasses implement:
      - scan()         → list of SignalResults
      - run()          → main async loop
    """
    name: str = "base"
    scan_interval_sec: int = 300

    def __init__(
        self,
        poly_exec: PolyExec,
        binance_exec: BinanceExec,
        tracker: OrderTracker,
        portfolio_usdc: float,
    ):
        self._poly = poly_exec
        self._binance = binance_exec
        self._tracker = tracker
        self._portfolio_usdc = portfolio_usdc
        self._running = False

    @abstractmethod
    async def scan(self) -> list[SignalResult]:
        ...

    async def on_signal(self, signal: SignalResult) -> bool:
        """
        Process a signal: size it, check risk, execute.
        Returns True if order was placed.
        Emits Telegram fill alert and pushes to bot_state signals_buffer on success.
        """
        if is_halted():
            log.warning("[%s] Trading halted, skipping signal: %s", self.name, signal)
            return False

        # Compute position size via Kelly
        sizing = compute_sizing(
            model_prob=signal.model_prob,
            market_price=signal.market_price,
            strategy=signal.strategy,
            portfolio_usdc=self._portfolio_usdc,
        )
        if not sizing:
            log.debug("[%s] No sizing for signal: %s", self.name, signal)
            return False

        # Check risk limits
        current_positions = {
            mid: {"usdc": p.size_usdc, "category": p.category}
            for mid, p in self._tracker.positions.items()
        }
        allowed, reason = check_position_allowed(
            proposed_usdc=sizing.position_usdc,
            current_portfolio=self._portfolio_usdc,
            current_positions=current_positions,
            new_category="other",  # strategies override this
        )
        if not allowed:
            log.info("[%s] Position blocked: %s", self.name, reason)
            return False

        # Execute
        success = await self._execute_signal(signal, sizing.position_usdc)

        if success:
            # Push signal to UI feed
            try:
                from ui.backend.state import bot_state
                bot_state.signals_buffer.append(signal)
            except Exception:
                pass

            # Telegram fill alert (fire-and-forget, don't await to avoid blocking)
            asyncio.create_task(self._send_fill_alert(signal, sizing.position_usdc))

        return success

    async def _send_fill_alert(self, signal: SignalResult, size_usdc: float):
        """Send Telegram notification after a fill."""
        try:
            from monitoring.alerts import alert_fill
            await alert_fill(
                market_id=signal.market_id,
                direction=signal.direction,
                price=signal.market_price,
                size_usdc=size_usdc,
                strategy=signal.strategy,
            )
        except Exception as exc:
            log.debug("fill alert failed: %s", exc)

    async def _execute_signal(self, signal: SignalResult, size_usdc: float) -> bool:
        """Default: TAKER market order. Override in subclass for MAKER behavior."""
        order = self._poly.buy_market(
            market_id=signal.market_id,
            token_id=signal.token_id,
            size_usdc=size_usdc,
            strategy=signal.strategy,
        )
        if order:
            self._tracker.open_position(
                market_id=signal.market_id,
                token_id=signal.token_id,
                direction=signal.direction,
                strategy=signal.strategy,
                entry_price=signal.market_price,
                size_usdc=size_usdc,
            )
            return True
        return False

    async def run(self):
        """Main strategy loop."""
        self._running = True
        log.info("[%s] Strategy started (interval=%ds)", self.name, self.scan_interval_sec)
        while self._running:
            try:
                signals = await self.scan()
                for sig in signals:
                    await self.on_signal(sig)
            except asyncio.CancelledError:
                break
            except Exception as e:
                log.error("[%s] Error in scan loop: %s", self.name, e, exc_info=True)
            await asyncio.sleep(self.scan_interval_sec)

    def stop(self):
        self._running = False
