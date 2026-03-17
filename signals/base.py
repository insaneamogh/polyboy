"""Base types for all signals."""
from __future__ import annotations
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional


class SignalStrength(Enum):
    WEAK = "weak"       # edge 3–6%
    MEDIUM = "medium"   # edge 6–12%
    STRONG = "strong"   # edge > 12%

    @classmethod
    def from_edge(cls, edge: float) -> "SignalStrength":
        edge = abs(edge)
        if edge > 0.12:
            return cls.STRONG
        if edge > 0.06:
            return cls.MEDIUM
        return cls.WEAK


@dataclass
class SignalResult:
    market_id: str
    token_id: str           # YES token_id
    direction: str          # "YES" | "NO"
    model_prob: float       # model's estimate of true P(YES)
    market_price: float     # current YES midprice
    edge: float             # model_prob - market_price  (positive = YES underpriced)
    confidence: float       # 0–1
    strategy: str           # which signal generated this
    rationale: str = ""
    strength: SignalStrength = field(init=False)

    def __post_init__(self):
        self.strength = SignalStrength.from_edge(self.edge)

    @property
    def expected_value(self) -> float:
        """EV per dollar risked (buying YES at market_price)."""
        return self.model_prob - self.market_price

    @property
    def is_actionable(self) -> bool:
        return abs(self.edge) >= 0.03 and self.confidence >= 0.50

    def __repr__(self) -> str:
        return (
            f"Signal({self.strategy} | {self.direction} | "
            f"edge={self.edge:+.3f} conf={self.confidence:.2f} "
            f"[{self.strength.value}])"
        )
