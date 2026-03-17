"""
Portfolio risk manager.
Enforces:
  - Max drawdown halt (20%)
  - Daily loss limit (-5%)
  - Max total exposure (60%)
  - Category correlation limits (20% per category)
  - Terminal decay on positions near expiry
"""
from __future__ import annotations

import logging
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timezone, date
from typing import Optional

from config.settings import (
    MAX_DRAWDOWN_PCT,
    MAX_DAILY_LOSS_PCT,
    MAX_TOTAL_EXPOSURE_PCT,
    MAX_CATEGORY_EXPOSURE_PCT,
    MAX_PORTFOLIO_USDC,
    TERMINAL_DECAY_ENABLED,
    TERMINAL_DECAY_THRESHOLD_DAYS,
)

log = logging.getLogger(__name__)


@dataclass
class RiskState:
    portfolio_peak: float = MAX_PORTFOLIO_USDC
    daily_start_value: float = MAX_PORTFOLIO_USDC
    daily_date: date = field(default_factory=lambda: datetime.now(timezone.utc).date())
    trading_halted: bool = False
    halt_reason: str = ""


_state = RiskState()


def update_portfolio_value(current_value: float):
    """Call this whenever portfolio value changes."""
    today = datetime.now(timezone.utc).date()
    if today != _state.daily_date:
        _state.daily_start_value = current_value
        _state.daily_date = today

    if current_value > _state.portfolio_peak:
        _state.portfolio_peak = current_value

    drawdown = (_state.portfolio_peak - current_value) / _state.portfolio_peak
    daily_loss = (_state.daily_start_value - current_value) / _state.daily_start_value

    if drawdown >= MAX_DRAWDOWN_PCT:
        _state.trading_halted = True
        _state.halt_reason = f"Max drawdown hit: {drawdown:.1%} >= {MAX_DRAWDOWN_PCT:.1%}"
        log.warning("TRADING HALTED: %s", _state.halt_reason)

    elif daily_loss >= MAX_DAILY_LOSS_PCT:
        _state.trading_halted = True
        _state.halt_reason = f"Daily loss limit hit: {daily_loss:.1%} >= {MAX_DAILY_LOSS_PCT:.1%}"
        log.warning("TRADING HALTED: %s", _state.halt_reason)


def resume_trading():
    """Manually resume after halt review."""
    _state.trading_halted = False
    _state.halt_reason = ""
    log.info("Trading resumed manually.")


def is_halted() -> bool:
    return _state.trading_halted


def check_position_allowed(
    proposed_usdc: float,
    current_portfolio: float,
    current_positions: dict,         # {market_id: {"usdc": float, "category": str}}
    new_category: str,
) -> tuple[bool, str]:
    """
    Returns (allowed, reason).
    Checks total exposure and category concentration.
    """
    if _state.trading_halted:
        return False, f"Halted: {_state.halt_reason}"

    # Total exposure check
    total_deployed = sum(p["usdc"] for p in current_positions.values())
    new_total = total_deployed + proposed_usdc
    max_total = current_portfolio * MAX_TOTAL_EXPOSURE_PCT
    if new_total > max_total:
        return False, (
            f"Total exposure ${new_total:.0f} would exceed limit "
            f"${max_total:.0f} ({MAX_TOTAL_EXPOSURE_PCT:.0%} of portfolio)"
        )

    # Category concentration check
    cat_totals: dict[str, float] = defaultdict(float)
    for pos in current_positions.values():
        cat_totals[pos.get("category", "other")] += pos["usdc"]
    cat_totals[new_category] += proposed_usdc

    max_cat = current_portfolio * MAX_CATEGORY_EXPOSURE_PCT
    cat_val = cat_totals[new_category]
    if cat_val > max_cat:
        return False, (
            f"Category '{new_category}' exposure ${cat_val:.0f} would exceed "
            f"${max_cat:.0f} ({MAX_CATEGORY_EXPOSURE_PCT:.0%} of portfolio)"
        )

    return True, "OK"


def adjust_for_terminal_decay(
    position_usdc: float,
    days_remaining: float,
    days_initial: float = 30.0,
) -> float:
    """
    Reduce position size as expiry approaches.
    Position(t) = Initial * sqrt(T_remaining / T_initial)
    Only applied when days_remaining < TERMINAL_DECAY_THRESHOLD_DAYS.
    """
    if not TERMINAL_DECAY_ENABLED:
        return position_usdc
    if days_remaining >= TERMINAL_DECAY_THRESHOLD_DAYS:
        return position_usdc
    import numpy as np
    factor = float(np.sqrt(max(days_remaining, 0.01) / days_initial))
    decayed = position_usdc * factor
    log.debug(
        "Terminal decay: %.1f days left → factor=%.3f → $%.2f → $%.2f",
        days_remaining, factor, position_usdc, decayed
    )
    return max(decayed, 1.0)


def get_risk_summary() -> dict:
    return {
        "halted": _state.trading_halted,
        "halt_reason": _state.halt_reason,
        "portfolio_peak": _state.portfolio_peak,
        "daily_start": _state.daily_start_value,
    }
