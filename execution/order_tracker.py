"""
Unified position and P&L tracking across Polymarket + Binance.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional

log = logging.getLogger(__name__)


@dataclass
class Position:
    market_id: str
    token_id: str
    direction: str          # "YES" | "NO"
    strategy: str
    entry_price: float
    size_usdc: float        # dollar amount deployed
    size_shares: float      # number of shares/tokens
    entry_time: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    current_price: float = 0.0
    days_initial: float = 30.0
    category: str = "other"

    # Running extremes
    max_adverse_excursion: float = 0.0   # MAE: deepest drawdown from entry
    max_favorable_excursion: float = 0.0  # MFE: best profit from entry

    # Hedge info (Binance)
    hedge_symbol: Optional[str] = None
    hedge_size: float = 0.0
    hedge_side: str = ""

    @property
    def unrealized_pnl(self) -> float:
        if self.current_price == 0:
            return 0.0
        return (self.current_price - self.entry_price) * self.size_shares

    @property
    def unrealized_pnl_pct(self) -> float:
        if self.entry_price == 0:
            return 0.0
        return (self.current_price - self.entry_price) / self.entry_price

    def update_price(self, new_price: float):
        self.current_price = new_price
        pnl = self.unrealized_pnl
        if pnl < self.max_adverse_excursion:
            self.max_adverse_excursion = pnl
        if pnl > self.max_favorable_excursion:
            self.max_favorable_excursion = pnl


@dataclass
class ClosedTrade:
    market_id: str
    strategy: str
    direction: str
    entry_price: float
    exit_price: float
    size_shares: float
    realized_pnl: float
    realized_pnl_pct: float
    mae: float
    mfe: float
    hold_time_hours: float
    exit_reason: str    # "target", "stop", "expiry", "manual"


class OrderTracker:
    def __init__(self):
        self.positions: dict[str, Position] = {}    # market_id → Position
        self.closed_trades: list[ClosedTrade] = []
        self._total_realized_pnl: float = 0.0

    def open_position(
        self,
        market_id: str,
        token_id: str,
        direction: str,
        strategy: str,
        entry_price: float,
        size_usdc: float,
        category: str = "other",
        days_initial: float = 30.0,
        hedge_symbol: Optional[str] = None,
        hedge_size: float = 0.0,
        hedge_side: str = "",
    ) -> Position:
        size_shares = size_usdc / entry_price if entry_price > 0 else 0
        pos = Position(
            market_id=market_id,
            token_id=token_id,
            direction=direction,
            strategy=strategy,
            entry_price=entry_price,
            size_usdc=size_usdc,
            size_shares=size_shares,
            current_price=entry_price,
            days_initial=days_initial,
            category=category,
            hedge_symbol=hedge_symbol,
            hedge_size=hedge_size,
            hedge_side=hedge_side,
        )
        self.positions[market_id] = pos
        log.info(
            "OPEN %s %s %s @ %.3f $%.2f [%s]",
            strategy, direction, market_id[:10], entry_price, size_usdc, category
        )
        return pos

    def close_position(
        self,
        market_id: str,
        exit_price: float,
        exit_reason: str = "manual",
    ) -> Optional[ClosedTrade]:
        pos = self.positions.pop(market_id, None)
        if not pos:
            log.warning("close_position: no open position for %s", market_id)
            return None

        realized_pnl = (exit_price - pos.entry_price) * pos.size_shares
        pnl_pct = (exit_price - pos.entry_price) / pos.entry_price if pos.entry_price else 0
        hold_hours = (datetime.now(timezone.utc) - pos.entry_time).total_seconds() / 3600

        trade = ClosedTrade(
            market_id=market_id,
            strategy=pos.strategy,
            direction=pos.direction,
            entry_price=pos.entry_price,
            exit_price=exit_price,
            size_shares=pos.size_shares,
            realized_pnl=realized_pnl,
            realized_pnl_pct=pnl_pct,
            mae=pos.max_adverse_excursion,
            mfe=pos.max_favorable_excursion,
            hold_time_hours=hold_hours,
            exit_reason=exit_reason,
        )
        self.closed_trades.append(trade)
        self._total_realized_pnl += realized_pnl

        log.info(
            "CLOSE %s %s @ %.3f → pnl=$%.2f (%.1f%%) [%s]",
            pos.direction, market_id[:10], exit_price, realized_pnl, pnl_pct * 100, exit_reason
        )
        return trade

    def update_prices(self, prices: dict[str, float]):
        """Update current prices for all open positions. prices: {market_id: price}"""
        for mid, price in prices.items():
            if mid in self.positions:
                self.positions[mid].update_price(price)

    def total_deployed_usdc(self) -> float:
        return sum(p.size_usdc for p in self.positions.values())

    def positions_by_category(self) -> dict[str, list[Position]]:
        result: dict[str, list[Position]] = {}
        for pos in self.positions.values():
            result.setdefault(pos.category, []).append(pos)
        return result

    def total_realized_pnl(self) -> float:
        return self._total_realized_pnl

    def win_rate(self) -> float:
        if not self.closed_trades:
            return 0.0
        wins = sum(1 for t in self.closed_trades if t.realized_pnl > 0)
        return wins / len(self.closed_trades)

    def summary(self) -> dict:
        return {
            "open_positions": len(self.positions),
            "deployed_usdc": self.total_deployed_usdc(),
            "realized_pnl": self.total_realized_pnl(),
            "closed_trades": len(self.closed_trades),
            "win_rate": self.win_rate(),
        }
