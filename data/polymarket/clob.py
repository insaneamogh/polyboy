"""
Polymarket CLOB API wrapper.
Wraps py-clob-client with typed methods and credential caching.
"""
from __future__ import annotations

import os
import json
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

log = logging.getLogger(__name__)

CREDS_CACHE = Path(".poly_creds.json")


@dataclass
class OrderBook:
    token_id: str
    bids: list[tuple[float, float]]   # [(price, size), ...]
    asks: list[tuple[float, float]]
    midprice: float
    spread: float

    @classmethod
    def from_raw(cls, token_id: str, raw: dict) -> "OrderBook":
        bids = sorted(
            [(float(b["price"]), float(b["size"])) for b in raw.get("bids", [])],
            key=lambda x: x[0], reverse=True
        )
        asks = sorted(
            [(float(a["price"]), float(a["size"])) for a in raw.get("asks", [])],
            key=lambda x: x[0]
        )
        best_bid = bids[0][0] if bids else 0.0
        best_ask = asks[0][0] if asks else 1.0
        mid = (best_bid + best_ask) / 2
        spread = best_ask - best_bid
        return cls(token_id=token_id, bids=bids, asks=asks, midprice=mid, spread=spread)


@dataclass
class Fill:
    order_id: str
    token_id: str
    side: str       # "BUY" | "SELL"
    price: float
    size: float
    fee: float
    timestamp: str


class PolymarketCLOB:
    """
    Thread-safe wrapper around py-clob-client's ClobClient.
    Handles credential derivation, caching, and all order operations.
    """

    def __init__(self):
        from config.settings import (
            POLY_HOST, POLY_PRIVATE_KEY, POLY_CHAIN_ID,
            POLY_API_KEY, POLY_SECRET, POLY_PASSPHRASE,
            POLY_SIGNATURE_TYPE
        )
        from py_clob_client.client import ClobClient
        from py_clob_client.clob_types import ApiCreds

        self._client = ClobClient(
            POLY_HOST,
            key=POLY_PRIVATE_KEY,
            chain_id=POLY_CHAIN_ID,
            signature_type=POLY_SIGNATURE_TYPE,
        )

        # Use cached / env creds if available, otherwise derive
        if POLY_API_KEY and POLY_SECRET and POLY_PASSPHRASE:
            creds = ApiCreds(
                api_key=POLY_API_KEY,
                api_secret=POLY_SECRET,
                api_passphrase=POLY_PASSPHRASE,
            )
        elif CREDS_CACHE.exists():
            data = json.loads(CREDS_CACHE.read_text())
            creds = ApiCreds(
                api_key=data["api_key"],
                api_secret=data["api_secret"],
                api_passphrase=data["api_passphrase"],
            )
            log.info("Loaded API credentials from cache.")
        else:
            log.info("Deriving API credentials from wallet (first run)...")
            creds = self._client.create_or_derive_api_creds()
            CREDS_CACHE.write_text(json.dumps({
                "api_key": creds.api_key,
                "api_secret": creds.api_secret,
                "api_passphrase": creds.api_passphrase,
            }))
            log.info("Credentials saved to %s", CREDS_CACHE)

        self._client.set_api_creds(creds)

    # ─── Market data ──────────────────────────────────────────────────────────

    def get_orderbook(self, token_id: str) -> OrderBook:
        raw = self._client.get_order_book(token_id)
        return OrderBook.from_raw(token_id, raw)

    def get_midprice(self, token_id: str) -> float:
        ob = self.get_orderbook(token_id)
        return ob.midprice

    def get_last_trade_price(self, token_id: str) -> Optional[float]:
        try:
            trades = self._client.get_trades({"token_id": token_id, "limit": 1})
            if trades:
                return float(trades[0]["price"])
        except Exception:
            pass
        return None

    # ─── Account ──────────────────────────────────────────────────────────────

    def get_balance(self) -> float:
        """Returns available USDC balance."""
        try:
            bal = self._client.get_balance()
            return float(bal)
        except Exception as e:
            log.error("get_balance failed: %s", e)
            return 0.0

    def get_open_orders(self) -> list[dict]:
        try:
            return self._client.get_orders() or []
        except Exception as e:
            log.error("get_open_orders failed: %s", e)
            return []

    # ─── Order placement ──────────────────────────────────────────────────────

    def place_limit_order(
        self,
        token_id: str,
        side: str,       # "BUY" | "SELL"
        price: float,
        size: float,
        tick_size: str = "0.01",
    ) -> Optional[str]:
        """Place a GTC limit order. Returns order_id or None on failure."""
        from py_clob_client.clob_types import OrderArgs, OrderType
        from py_clob_client.order_builder.constants import BUY, SELL
        from config.settings import PAPER_TRADING

        if PAPER_TRADING:
            oid = f"paper_{token_id[:8]}_{side}_{price}"
            log.info("[PAPER] LIMIT %s %s @ %.3f size=%.2f → %s", side, token_id[:10], price, size, oid)
            return oid

        try:
            order_args = OrderArgs(
                token_id=token_id,
                price=price,
                size=size,
                side=BUY if side == "BUY" else SELL,
            )
            signed = self._client.create_and_post_order(order_args)
            oid = signed.get("orderID") or signed.get("id")
            log.info("LIMIT %s %s @ %.3f size=%.2f → %s", side, token_id[:10], price, size, oid)
            return oid
        except Exception as e:
            log.error("place_limit_order failed: %s", e)
            return None

    def place_market_order(
        self,
        token_id: str,
        side: str,
        size: float,
        tick_size: str = "0.01",
    ) -> Optional[str]:
        """Place a FOK market order. Returns order_id or None."""
        from py_clob_client.clob_types import MarketOrderArgs
        from py_clob_client.order_builder.constants import BUY, SELL
        from config.settings import PAPER_TRADING

        if PAPER_TRADING:
            oid = f"paper_mkt_{token_id[:8]}_{side}"
            log.info("[PAPER] MARKET %s %s size=%.2f → %s", side, token_id[:10], size, oid)
            return oid

        try:
            order_args = MarketOrderArgs(
                token_id=token_id,
                amount=size,
            )
            resp = self._client.create_market_order(order_args)
            oid = resp.get("orderID") or resp.get("id")
            log.info("MARKET %s %s size=%.2f → %s", side, token_id[:10], size, oid)
            return oid
        except Exception as e:
            log.error("place_market_order failed: %s", e)
            return None

    def cancel_order(self, order_id: str) -> bool:
        from config.settings import PAPER_TRADING
        if PAPER_TRADING:
            log.info("[PAPER] CANCEL %s", order_id)
            return True
        try:
            self._client.cancel(order_id)
            return True
        except Exception as e:
            log.error("cancel_order %s failed: %s", order_id, e)
            return False

    def cancel_all(self) -> bool:
        from config.settings import PAPER_TRADING
        if PAPER_TRADING:
            log.info("[PAPER] CANCEL ALL")
            return True
        try:
            self._client.cancel_all()
            return True
        except Exception as e:
            log.error("cancel_all failed: %s", e)
            return False

    def get_fills(self, limit: int = 50) -> list[Fill]:
        try:
            raw = self._client.get_trades({"limit": limit}) or []
            fills = []
            for t in raw:
                fills.append(Fill(
                    order_id=t.get("orderId", ""),
                    token_id=t.get("asset_id", ""),
                    side=t.get("side", ""),
                    price=float(t.get("price", 0)),
                    size=float(t.get("size", 0)),
                    fee=float(t.get("fee_rate_bps", 0)) / 10000,
                    timestamp=t.get("timestamp", ""),
                ))
            return fills
        except Exception as e:
            log.error("get_fills failed: %s", e)
            return []
