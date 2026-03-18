"""
Polymarket + Binance Automated Trading Bot
==========================================
Main async orchestrator. Starts all strategies, data streams, monitoring.

Usage:
  python main.py               # live (or paper, based on .env PAPER_TRADING=true)
  python main.py --paper       # force paper trading mode

Prerequisites:
  1. cp .env.example .env && fill in keys
  2. python scripts/setup_wallet.py   (generate wallet)
  3. python scripts/setup_wallet.py --approve  (set USDC allowances)
  4. pip install -r requirements.txt
  5. python scripts/train_rf.py       (optional: train RF model)
"""
from __future__ import annotations

import asyncio
import logging
import signal
import sys
from datetime import datetime, timezone

from dotenv import load_dotenv
load_dotenv()

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler("polybot.log"),
    ]
)
log = logging.getLogger("polybot")


async def startup_reconcile(clob, poly_exec, binance_exec, tracker, paper_trading: bool):
    """
    On startup, re-discover open orders and positions from exchanges.
    Prevents double-ordering after a crash/restart.
    """
    log.info("Running startup reconciliation...")

    # ── Polymarket: restore open limit orders ──────────────────────────────────
    try:
        from execution.poly_exec import ManagedOrder, OrderState
        open_orders = clob.get_open_orders()
        if open_orders:
            log.info("Found %d open Polymarket orders — re-registering", len(open_orders))
            for o in open_orders:
                oid = o.get("id") or o.get("orderID", "")
                if oid and oid not in poly_exec._orders:
                    mo = ManagedOrder(
                        order_id=oid,
                        market_id=o.get("market", ""),
                        token_id=o.get("asset_id", ""),
                        side=o.get("side", "BUY").upper(),
                        order_type="LIMIT",
                        price=float(o.get("price", 0)),
                        size_usdc=float(o.get("original_size", 0)),
                        state=OrderState.OPEN,
                        strategy="reconciled",
                    )
                    poly_exec._orders[oid] = mo
    except Exception as exc:
        log.warning("Startup reconcile (Polymarket) failed: %s", exc)

    # ── Binance: log open futures positions ────────────────────────────────────
    if not paper_trading:
        try:
            positions = binance_exec.get_all_positions()
            if positions:
                log.info("Found %d open Binance futures positions:", len(positions))
                for p in positions:
                    log.info(
                        "  %s  side=%s  size=%s  unrealized_pnl=%s",
                        p.get("symbol"), p.get("side"), p.get("contracts"), p.get("unrealizedPnl"),
                    )
        except Exception as exc:
            log.warning("Startup reconcile (Binance) failed: %s", exc)

    log.info("Startup reconciliation complete.")


async def main():
    from config.settings import (
        POLY_PRIVATE_KEY, BINANCE_API_KEY, ANTHROPIC_API_KEY,
        PAPER_TRADING, MAX_PORTFOLIO_USDC, BINANCE_SYMBOLS,
        TELEGRAM_BOT_TOKEN,
    )

    # ── Validate config ────────────────────────────────────────────────────────
    if not POLY_PRIVATE_KEY:
        log.error("POLY_PRIVATE_KEY not set. Run: python scripts/setup_wallet.py")
        sys.exit(1)
    if not ANTHROPIC_API_KEY:
        log.error("ANTHROPIC_API_KEY not set.")
        sys.exit(1)

    mode = "PAPER" if PAPER_TRADING else "LIVE"
    log.info("=" * 60)
    log.info("  POLYBOT starting [%s mode]", mode)
    log.info("  Portfolio: $%.2f", MAX_PORTFOLIO_USDC)
    if not BINANCE_API_KEY:
        log.warning("  BINANCE_API_KEY not set — Binance strategy will be disabled")
    if TELEGRAM_BOT_TOKEN:
        log.info("  Telegram alerts: enabled")
    log.info("=" * 60)

    # ── Initialize data clients ────────────────────────────────────────────────
    from data.polymarket.clob import PolymarketCLOB
    from data.polymarket.stream import PolymarketStream
    from data.binance.rest import BinanceREST
    from data.binance.stream import BinanceStream

    clob = PolymarketCLOB()
    binance_rest = BinanceREST()
    poly_stream = PolymarketStream()
    binance_stream = BinanceStream(BINANCE_SYMBOLS)

    # ── Initialize execution layer ─────────────────────────────────────────────
    from execution.poly_exec import PolyExec
    from execution.binance_exec import BinanceExec
    from execution.order_tracker import OrderTracker

    poly_exec = PolyExec(clob)
    binance_exec = BinanceExec(binance_rest)
    tracker = OrderTracker()

    # ── Portfolio value getter (live balance + deployed) ───────────────────────
    _portfolio_cache = MAX_PORTFOLIO_USDC

    def get_portfolio() -> float:
        nonlocal _portfolio_cache
        try:
            # Try to read live CLOB balance
            clob_balance = clob.get_balance()
            if clob_balance > 0:
                deployed = tracker.total_deployed_usdc()
                _portfolio_cache = clob_balance + deployed
        except Exception:
            pass
        return _portfolio_cache

    # ── Initialize risk manager ────────────────────────────────────────────────
    from sizing.risk import update_portfolio_value, get_risk_summary, resume_trading
    update_portfolio_value(_portfolio_cache)

    # ── Load RF model if available ─────────────────────────────────────────────
    from signals.rf_model import load_model
    load_model()

    # ── Initialize strategies ──────────────────────────────────────────────────
    from strategy.longshot_fade import LongshotFadeStrategy
    from strategy.llm_trader import LLMTraderStrategy
    from strategy.arb_trader import ArbTraderStrategy
    from strategy.binance_poly import BinancePolyStrategy

    common_args = dict(
        poly_exec=poly_exec,
        binance_exec=binance_exec,
        tracker=tracker,
        portfolio_usdc=_portfolio_cache,
    )

    longshot    = LongshotFadeStrategy(**common_args)
    llm_trader  = LLMTraderStrategy(**common_args)
    arb         = ArbTraderStrategy(**common_args)
    binance_poly = BinancePolyStrategy(**common_args, binance_rest=binance_rest)

    # ── Initialize monitoring ──────────────────────────────────────────────────
    from monitoring.dashboard import Dashboard
    from monitoring.alerts import send_daily_summary, alert_drawdown

    dashboard = Dashboard(tracker, get_portfolio)

    # ── Wire UI shared state ───────────────────────────────────────────────────
    from ui.backend.state import bot_state
    from ui.backend.server import start_ui_server
    from ui.backend.ws import ConnectionManager, broadcast_loop, equity_recorder

    bot_state.tracker = tracker
    bot_state.strategies = {
        "longshot_fade": longshot,
        "llm_trader":    llm_trader,
        "arb_trader":    arb,
        "binance_poly":  binance_poly,
    }
    bot_state.get_portfolio = get_portfolio

    ws_manager = ConnectionManager()
    log.info("UI server will start at http://0.0.0.0:8080")

    # ── Build token_id → market_id mapping for stream callback ─────────────────
    token_to_market: dict[str, str] = {}

    # ── Subscribe stream to active markets ─────────────────────────────────────
    from data.polymarket.gamma import get_active_markets
    try:
        active = get_active_markets(limit=50)
        token_ids = []
        for m in active:
            if m.yes_token_id:
                token_ids.append(m.yes_token_id)
                token_to_market[m.yes_token_id] = m.id
            if m.no_token_id:
                token_ids.append(m.no_token_id)
                token_to_market[m.no_token_id] = m.id
        poly_stream.subscribe(token_ids)
        log.info("Subscribed to %d token streams across %d markets", len(token_ids), len(active))
    except Exception as exc:
        log.warning("Could not subscribe to streams: %s", exc)

    # ── Wire orderbook stream to price tracker + OFI cache ─────────────────────
    def on_poly_update(update):
        # Correctly map token_id → market_id for price tracking
        market_id = token_to_market.get(update.token_id)
        if market_id:
            tracker.update_prices({market_id: update.midprice})

    def on_binance_update(update):
        pass   # BinancePolyStrategy reads prices directly via BinanceREST

    poly_stream.on_update(on_poly_update)
    binance_stream.on_update(on_binance_update)

    # ── Startup reconciliation ─────────────────────────────────────────────────
    await startup_reconcile(clob, poly_exec, binance_exec, tracker, PAPER_TRADING)

    # ── Portfolio monitor + drawdown alerts ────────────────────────────────────
    async def portfolio_monitor():
        last_drawdown_alert = 0.0
        while True:
            v = get_portfolio()
            update_portfolio_value(v)
            # Send drawdown alert if we crossed the warning threshold
            risk = get_risk_summary()
            peak = risk.get("portfolio_peak", v) or v
            dd = (peak - v) / peak if peak > 0 else 0.0
            from config.settings import ALERT_DRAWDOWN_WARNING_PCT
            if dd >= ALERT_DRAWDOWN_WARNING_PCT and dd > last_drawdown_alert + 0.02:
                last_drawdown_alert = dd
                asyncio.create_task(alert_drawdown(dd, v))
            await asyncio.sleep(60)

    # ── Daily summary + auto-resume after daily reset ──────────────────────────
    async def daily_summary_loop():
        while True:
            now = datetime.now(timezone.utc)
            seconds_until_midnight = (
                86400 - now.hour * 3600 - now.minute * 60 - now.second
            )
            await asyncio.sleep(seconds_until_midnight)

            # Daily summary first
            await send_daily_summary(tracker, get_portfolio())

            # Auto-resume if halted due to daily loss (resets at midnight)
            risk = get_risk_summary()
            if risk.get("halted") and "daily" in str(risk.get("halt_reason", "")).lower():
                update_portfolio_value(get_portfolio())  # resets daily_start_value
                resume_trading()
                log.info("Auto-resumed trading after daily loss reset (midnight UTC)")

    # ── Graceful shutdown ──────────────────────────────────────────────────────
    shutdown_event = asyncio.Event()

    def _handle_signal(*_):
        log.info("Shutdown signal received…")
        shutdown_event.set()

    loop = asyncio.get_event_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, _handle_signal)

    # ── Launch all coroutines ──────────────────────────────────────────────────
    t_longshot   = asyncio.create_task(longshot.run(),      name="longshot_fade")
    t_llm        = asyncio.create_task(llm_trader.run(),    name="llm_trader")
    t_arb        = asyncio.create_task(arb.run(),           name="arb_trader")
    t_bpoly      = asyncio.create_task(binance_poly.run(),  name="binance_poly")

    # Register strategy tasks so UI Controls page can stop/start them
    bot_state._strategy_tasks = {
        "longshot_fade": t_longshot,
        "llm_trader":    t_llm,
        "arb_trader":    t_arb,
        "binance_poly":  t_bpoly,
    }

    tasks = [
        t_longshot,
        t_llm,
        t_arb,
        t_bpoly,
        asyncio.create_task(portfolio_monitor(),                   name="portfolio_monitor"),
        asyncio.create_task(daily_summary_loop(),                  name="daily_summary"),
        asyncio.create_task(poly_stream.start(),                   name="poly_stream"),
        asyncio.create_task(binance_stream.start(),                name="binance_stream"),
        asyncio.create_task(dashboard.run(),                       name="dashboard"),
        asyncio.create_task(equity_recorder(bot_state),            name="equity_recorder"),
        asyncio.create_task(broadcast_loop(bot_state, ws_manager), name="ws_broadcast"),
        asyncio.create_task(start_ui_server(bot_state, ws_manager), name="ui_server"),
    ]

    log.info("All %d tasks launched. Bot running. UI: http://localhost:8080", len(tasks))

    # Wait for shutdown signal
    await shutdown_event.wait()

    log.info("Shutting down…")
    for t in tasks:
        t.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)

    log.info(
        "Final P&L: $%.2f | Trades: %d | Win rate: %.1f%%",
        tracker.total_realized_pnl(),
        len(tracker.closed_trades),
        tracker.win_rate() * 100,
    )


if __name__ == "__main__":
    if "--paper" in sys.argv:
        import os
        os.environ["PAPER_TRADING"] = "true"
    asyncio.run(main())
