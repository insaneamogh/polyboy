"""
Polymarket order execution — place, track, and cancel orders.
Wraps PolymarketCLOB with order-state machine and fill tracking.
"""
from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Optional

from data.polymarket.clob import PolymarketCLOB
from config.settings import LONGSHOT_ORDER_TIMEOUT_SEC, POLY_TICK_SIZE

log = logging.getLogger(__name__)


class OrderState(Enum):
    PENDING = "pending"
    OPEN = "open"
    PARTIALLY_FILLED = "partially_filled"
    FILLED = "filled"
    CANCELLED = "cancelled"
    FAILED = "failed"


@dataclass
class ManagedOrder:
    order_id: str
    market_id: str
    token_id: str
    side: str           # "BUY" | "SELL"
    order_type: str     # "LIMIT" | "MARKET"
    price: float
    size_usdc: float
    state: OrderState = OrderState.PENDING
    filled_size: float = 0.0
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    filled_at: Optional[datetime] = None
    strategy: str = ""


class PolyExec:
    def __init__(self, clob: PolymarketCLOB):
        self._clob = clob
        self._orders: dict[str, ManagedOrder] = {}   # order_id → ManagedOrder

    def _round_price(self, price: float) -> float:
        """Round price to Polymarket tick size (0.01)."""
        tick = float(POLY_TICK_SIZE)
        return round(round(price / tick) * tick, 4)

    def buy_market(
        self,
        market_id: str,
        token_id: str,
        size_usdc: float,
        strategy: str = "",
    ) -> Optional[ManagedOrder]:
        """Place a market BUY order (TAKER, immediate fill)."""
        oid = self._clob.place_market_order(token_id, "BUY", size_usdc)
        if not oid:
            return None
        order = ManagedOrder(
            order_id=oid, market_id=market_id, token_id=token_id,
            side="BUY", order_type="MARKET", price=0.0,
            size_usdc=size_usdc, state=OrderState.OPEN, strategy=strategy,
        )
        self._orders[oid] = order
        return order

    def sell_market(
        self,
        market_id: str,
        token_id: str,
        size_usdc: float,
        strategy: str = "",
    ) -> Optional[ManagedOrder]:
        """Place a market SELL order."""
        oid = self._clob.place_market_order(token_id, "SELL", size_usdc)
        if not oid:
            return None
        order = ManagedOrder(
            order_id=oid, market_id=market_id, token_id=token_id,
            side="SELL", order_type="MARKET", price=0.0,
            size_usdc=size_usdc, state=OrderState.OPEN, strategy=strategy,
        )
        self._orders[oid] = order
        return order

    def buy_limit(
        self,
        market_id: str,
        token_id: str,
        price: float,
        size_usdc: float,
        strategy: str = "",
    ) -> Optional[ManagedOrder]:
        """Place a GTC limit BUY (MAKER)."""
        price = self._round_price(price)
        oid = self._clob.place_limit_order(token_id, "BUY", price, size_usdc)
        if not oid:
            return None
        order = ManagedOrder(
            order_id=oid, market_id=market_id, token_id=token_id,
            side="BUY", order_type="LIMIT", price=price,
            size_usdc=size_usdc, state=OrderState.OPEN, strategy=strategy,
        )
        self._orders[oid] = order
        return order

    def sell_limit(
        self,
        market_id: str,
        token_id: str,
        price: float,
        size_usdc: float,
        strategy: str = "",
    ) -> Optional[ManagedOrder]:
        """Place a GTC limit SELL (MAKER)."""
        price = self._round_price(price)
        oid = self._clob.place_limit_order(token_id, "SELL", price, size_usdc)
        if not oid:
            return None
        order = ManagedOrder(
            order_id=oid, market_id=market_id, token_id=token_id,
            side="SELL", order_type="LIMIT", price=price,
            size_usdc=size_usdc, state=OrderState.OPEN, strategy=strategy,
        )
        self._orders[oid] = order
        return order

    def cancel_order(self, order_id: str) -> bool:
        ok = self._clob.cancel_order(order_id)
        if ok and order_id in self._orders:
            self._orders[order_id].state = OrderState.CANCELLED
        return ok

    def cancel_stale_orders(self, timeout_sec: int = LONGSHOT_ORDER_TIMEOUT_SEC):
        """Cancel any LIMIT orders open longer than timeout_sec."""
        now = datetime.now(timezone.utc)
        to_cancel = [
            oid for oid, o in self._orders.items()
            if o.order_type == "LIMIT"
            and o.state == OrderState.OPEN
            and (now - o.created_at).total_seconds() > timeout_sec
        ]
        for oid in to_cancel:
            log.info("Cancelling stale order %s", oid)
            self.cancel_order(oid)

    def open_orders(self) -> list[ManagedOrder]:
        return [o for o in self._orders.values() if o.state == OrderState.OPEN]

    def get_order(self, order_id: str) -> Optional[ManagedOrder]:
        return self._orders.get(order_id)
