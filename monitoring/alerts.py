"""
Telegram alerts for fills, drawdown warnings, arb hits, and daily P&L summary.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone

import httpx

from config.settings import (
    TELEGRAM_BOT_TOKEN,
    TELEGRAM_CHAT_ID,
    ALERT_MIN_FILL_USDC,
    ALERT_DRAWDOWN_WARNING_PCT,
    PAPER_TRADING,
)

log = logging.getLogger(__name__)

_TELEGRAM_URL = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"


async def _send(message: str):
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        log.debug("Telegram not configured, skipping alert")
        return
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            await client.post(_TELEGRAM_URL, json={
                "chat_id": TELEGRAM_CHAT_ID,
                "text": message,
                "parse_mode": "Markdown",
            })
    except Exception as e:
        log.warning("Telegram alert failed: %s", e)


async def alert_fill(
    market_id: str,
    direction: str,
    price: float,
    size_usdc: float,
    strategy: str,
):
    if size_usdc < ALERT_MIN_FILL_USDC:
        return
    mode = "📄 PAPER" if PAPER_TRADING else "✅ LIVE"
    msg = (
        f"*{mode} FILL*\n"
        f"Strategy: `{strategy}`\n"
        f"Market: `{market_id[:20]}`\n"
        f"Direction: *{direction}* @ `{price:.3f}`\n"
        f"Size: `${size_usdc:.2f}`\n"
        f"Time: {datetime.now(timezone.utc).strftime('%H:%M:%S UTC')}"
    )
    await _send(msg)


async def alert_drawdown(current_drawdown: float, portfolio_value: float):
    if current_drawdown < ALERT_DRAWDOWN_WARNING_PCT:
        return
    msg = (
        f"⚠️ *DRAWDOWN WARNING*\n"
        f"Current drawdown: `{current_drawdown:.1%}`\n"
        f"Portfolio value: `${portfolio_value:.2f}`\n"
        f"Time: {datetime.now(timezone.utc).strftime('%H:%M:%S UTC')}"
    )
    await _send(msg)


async def alert_arb(market_question: str, gap: float, profit_pct: float):
    msg = (
        f"🔄 *ARB OPPORTUNITY*\n"
        f"Market: `{market_question[:50]}`\n"
        f"Gap: `{gap:.4f}` | Profit: `{profit_pct:.2%}`\n"
        f"Time: {datetime.now(timezone.utc).strftime('%H:%M:%S UTC')}"
    )
    await _send(msg)


async def send_daily_summary(tracker, portfolio_usdc: float):
    from execution.order_tracker import OrderTracker
    realized = tracker.total_realized_pnl()
    trades = len(tracker.closed_trades)
    wr = tracker.win_rate()
    deployed = tracker.total_deployed_usdc()

    sign = "📈" if realized >= 0 else "📉"
    mode = "PAPER" if PAPER_TRADING else "LIVE"
    msg = (
        f"{sign} *Daily Summary [{mode}]*\n"
        f"Date: {datetime.now(timezone.utc).strftime('%Y-%m-%d')}\n"
        f"Portfolio: `${portfolio_usdc:.2f}`\n"
        f"Realized P&L: `${realized:+.2f}`\n"
        f"Deployed: `${deployed:.2f}`\n"
        f"Trades today: `{trades}`\n"
        f"Win rate: `{wr:.1%}`"
    )
    await _send(msg)
