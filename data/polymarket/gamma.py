"""
Polymarket Gamma API client (public, no auth required).
Fetches market metadata, events, and resolution data.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional

import requests

from config.settings import (
    POLY_GAMMA_HOST,
    GAMMA_DEFAULT_LIMIT,
    GAMMA_MIN_VOLUME_24H,
    GAMMA_MIN_LIQUIDITY,
)

log = logging.getLogger(__name__)

_SESSION = requests.Session()
_SESSION.headers["Accept"] = "application/json"


@dataclass
class Market:
    id: str
    question: str
    slug: str
    end_date: Optional[datetime]
    yes_token_id: str
    no_token_id: str
    yes_price: float
    no_price: float
    volume_24h: float
    liquidity: float
    category: str
    active: bool
    closed: bool
    resolved: bool
    neg_risk: bool = False

    @property
    def days_to_expiry(self) -> float:
        if not self.end_date:
            return 999.0
        now = datetime.now(timezone.utc)
        if self.end_date.tzinfo is None:
            self.end_date = self.end_date.replace(tzinfo=timezone.utc)
        delta = self.end_date - now
        return max(delta.total_seconds() / 86400, 0.0)

    @property
    def bid_ask_midprice(self) -> float:
        return (self.yes_price + (1 - self.no_price)) / 2

    @classmethod
    def from_raw(cls, raw: dict) -> "Market":
        tokens = raw.get("clobTokenIds", [])
        yes_token = tokens[0] if len(tokens) > 0 else ""
        no_token = tokens[1] if len(tokens) > 1 else ""

        end_date = None
        if raw.get("endDateIso"):
            try:
                end_date = datetime.fromisoformat(raw["endDateIso"].replace("Z", "+00:00"))
            except ValueError:
                pass

        # Prices: outcomePrices is ["yes_price", "no_price"]
        prices = raw.get("outcomePrices", ["0.5", "0.5"])
        yes_price = float(prices[0]) if prices else 0.5
        no_price = float(prices[1]) if len(prices) > 1 else (1 - yes_price)

        return cls(
            id=raw.get("id", ""),
            question=raw.get("question", ""),
            slug=raw.get("slug", ""),
            end_date=end_date,
            yes_token_id=yes_token,
            no_token_id=no_token,
            yes_price=yes_price,
            no_price=no_price,
            volume_24h=float(raw.get("volume24hr", 0) or 0),
            liquidity=float(raw.get("liquidity", 0) or 0),
            category=raw.get("category", ""),
            active=raw.get("active", False),
            closed=raw.get("closed", False),
            resolved=raw.get("resolved", False),
            neg_risk=raw.get("negRisk", False),
        )


def _get(endpoint: str, params: dict = None) -> list | dict:
    url = f"{POLY_GAMMA_HOST}{endpoint}"
    try:
        r = _SESSION.get(url, params=params, timeout=10)
        r.raise_for_status()
        return r.json()
    except requests.RequestException as e:
        log.error("Gamma API %s failed: %s", endpoint, e)
        return []


def get_active_markets(
    limit: int = GAMMA_DEFAULT_LIMIT,
    min_volume: float = GAMMA_MIN_VOLUME_24H,
    min_liquidity: float = GAMMA_MIN_LIQUIDITY,
    category: Optional[str] = None,
) -> list[Market]:
    params = {
        "active": "true",
        "closed": "false",
        "limit": limit,
        "order": "volume24hr",
        "ascending": "false",
    }
    if category:
        params["category"] = category

    raw_list = _get("/markets", params)
    markets = []
    for raw in raw_list:
        m = Market.from_raw(raw)
        if m.volume_24h >= min_volume and m.liquidity >= min_liquidity:
            markets.append(m)
    return markets


def get_market_by_slug(slug: str) -> Optional[Market]:
    raw_list = _get("/markets", {"slug": slug})
    if isinstance(raw_list, list) and raw_list:
        return Market.from_raw(raw_list[0])
    return None


def get_market_by_id(market_id: str) -> Optional[Market]:
    raw_list = _get("/markets", {"id": market_id})
    if isinstance(raw_list, list) and raw_list:
        return Market.from_raw(raw_list[0])
    return None


def search_markets(query: str, limit: int = 20) -> list[Market]:
    """Full-text search on market questions."""
    raw_list = _get("/markets", {"search": query, "limit": limit, "active": "true"})
    return [Market.from_raw(r) for r in raw_list]


def get_markets_by_category(category: str, limit: int = 50) -> list[Market]:
    return get_active_markets(limit=limit, category=category)


def get_crypto_markets(limit: int = 50) -> list[Market]:
    """Markets related to crypto prices — useful for Binance correlation."""
    crypto_terms = ["Bitcoin", "BTC", "Ethereum", "ETH", "crypto", "price", "Solana"]
    seen = set()
    results = []
    for term in crypto_terms:
        for m in search_markets(term, limit=20):
            if m.id not in seen:
                seen.add(m.id)
                results.append(m)
        if len(results) >= limit:
            break
    return results[:limit]


def get_all_active_binary_markets(limit: int = 200) -> list[Market]:
    """
    Returns all active binary markets (YES/NO only).
    Used for arbitrage scanning (complete-set check).
    """
    raw_list = _get("/markets", {
        "active": "true",
        "closed": "false",
        "limit": limit,
        "order": "liquidity",
        "ascending": "false",
    })
    markets = []
    for raw in raw_list:
        m = Market.from_raw(raw)
        # Binary: exactly 2 tokens
        if m.yes_token_id and m.no_token_id:
            markets.append(m)
    return markets
