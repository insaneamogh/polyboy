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


async def main():
    from config.settings import (
        POLY_PRIVATE_KEY, BINANCE_API_KEY, ANTHROPIC_API_KEY,
        PAPER_TRADING, MAX_PORTFOLIO_USDC, BINANCE_SYMBOLS
    )

    # Validate config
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
    log.info("=" * 60)

    # ── Initialize data clients ───────────────────────────────────────────────
    from data.polymarket.clob import PolymarketCLOB
    from data.polymarket.stream import PolymarketStream
    from data.binance.rest import BinanceREST
    from data.binance.stream import BinanceStream

    clob = PolymarketCLOB()
    binance_rest = BinanceREST()
    poly_stream = PolymarketStream()
    binance_stream = BinanceStream(BINANCE_SYMBOLS)

    # ── Initialize execution layer ────────────────────────────────────────────
    from execution.poly_exec import PolyExec
    from execution.binance_exec import BinanceExec
    from execution.order_tracker import OrderTracker

    poly_exec = PolyExec(clob)
    binance_exec = BinanceExec(binance_rest)
    tracker = OrderTracker()

    # ── Portfolio value getter ─────────────────────────────────────────────────
    portfolio_usdc = MAX_PORTFOLIO_USDC

    def get_portfolio() -> float:
        nonlocal portfolio_usdc
        try:
            balance = clob.get_balance()
            if balance > 0:
                portfolio_usdc = balance + tracker.total_deployed_usdc()
        except Exception:
            pass
        return portfolio_usdc

    # ── Initialize risk manager ────────────────────────────────────────────────
    from sizing.risk import update_portfolio_value
    update_portfolio_value(portfolio_usdc)

    # ── Load RF model if available ────────────────────────────────────────────
    from signals.rf_model import load_model
    load_model()

    # ── Initialize strategies ─────────────────────────────────────────────────
    from strategy.longshot_fade import LongshotFadeStrategy
    from strategy.llm_trader import LLMTraderStrategy
    from strategy.arb_trader import ArbTraderStrategy
    from strategy.binance_poly import BinancePolyStrategy

    common_args = dict(
        poly_exec=poly_exec,
        binance_exec=binance_exec,
        tracker=tracker,
        portfolio_usdc=portfolio_usdc,
    )

    longshot = LongshotFadeStrategy(**common_args)
    llm_trader = LLMTraderStrategy(**common_args)
    arb = ArbTraderStrategy(**common_args)
    binance_poly = BinancePolyStrategy(**common_args, binance_rest=binance_rest)

    # ── Initialize monitoring ─────────────────────────────────────────────────
    from monitoring.dashboard import Dashboard
    from monitoring.alerts import send_daily_summary

    dashboard = Dashboard(tracker, get_portfolio)

    # ── Wire UI shared state ──────────────────────────────────────────────────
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

    # Pre-register strategy tasks so toggle works from the UI
    ws_manager = ConnectionManager()
    log.info("UI server will start at http://0.0.0.0:8080")

    # ── Wire up orderbook stream to OFI signals ───────────────────────────────
    from signals.order_flow import ofi_signal

    def on_poly_update(update):
        # Feed live OFI into tracker price updates
        tracker.update_prices({
            # This is approximate — in production we'd map token_id → market_id
            update.token_id: update.midprice
        })

    poly_stream.on_update(on_poly_update)

    def on_binance_update(update):
        pass   # BinancePolyStrategy reads prices directly from BinanceREST

    binance_stream.on_update(on_binance_update)

    # ── Subscribe stream to active markets ────────────────────────────────────
    from data.polymarket.gamma import get_active_markets
    try:
        active = get_active_markets(limit=50)
        token_ids = []
        for m in active:
            if m.yes_token_id:
                token_ids.append(m.yes_token_id)
            if m.no_token_id:
                token_ids.append(m.no_token_id)
        poly_stream.subscribe(token_ids)
        log.info("Subscribed to %d token streams", len(token_ids))
    except Exception as e:
        log.warning("Could not subscribe to streams: %s", e)

    # ── Daily summary task ────────────────────────────────────────────────────
    async def daily_summary_loop():
        while True:
            now = datetime.now(timezone.utc)
            # Wait until midnight UTC
            seconds_until_midnight = (
                86400 - now.hour * 3600 - now.minute * 60 - now.second
            )
            await asyncio.sleep(seconds_until_midnight)
            await send_daily_summary(tracker, get_portfolio())

    # ── Portfolio value updater ───────────────────────────────────────────────
    async def portfolio_monitor():
        while True:
            v = get_portfolio()
            update_portfolio_value(v)
            await asyncio.sleep(60)

    # ── Graceful shutdown ─────────────────────────────────────────────────────
    shutdown_event = asyncio.Event()

    def _handle_signal(*_):
        log.info("Shutdown signal received...")
        shutdown_event.set()

    loop = asyncio.get_event_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, _handle_signal)

    # ── Launch all coroutines ─────────────────────────────────────────────────
    t_longshot   = asyncio.create_task(longshot.run(),      name="longshot_fade")
    t_llm        = asyncio.create_task(llm_trader.run(),    name="llm_trader")
    t_arb        = asyncio.create_task(arb.run(),           name="arb_trader")
    t_bpoly      = asyncio.create_task(binance_poly.run(),  name="binance_poly")

    # Register strategy tasks so the UI Controls page can stop/start them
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
        asyncio.create_task(portfolio_monitor(),               name="portfolio_monitor"),
        asyncio.create_task(daily_summary_loop(),              name="daily_summary"),
        asyncio.create_task(poly_stream.start(),               name="poly_stream"),
        asyncio.create_task(binance_stream.start(),            name="binance_stream"),
        asyncio.create_task(dashboard.run(),                   name="dashboard"),
        asyncio.create_task(equity_recorder(bot_state),        name="equity_recorder"),
        asyncio.create_task(broadcast_loop(bot_state, ws_manager), name="ws_broadcast"),
        asyncio.create_task(start_ui_server(bot_state, ws_manager), name="ui_server"),
    ]

    log.info("All %d tasks launched. Bot running. UI: http://localhost:8080", len(tasks))

    # Wait for shutdown signal
    await shutdown_event.wait()

    log.info("Shutting down...")
    for t in tasks:
        t.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)

    # Final summary
    log.info("Final P&L: $%.2f | Trades: %d | Win rate: %.1f%%",
             tracker.total_realized_pnl(),
             len(tracker.closed_trades),
             tracker.win_rate() * 100)


if __name__ == "__main__":
    if "--paper" in sys.argv:
        import os
        os.environ["PAPER_TRADING"] = "true"
    asyncio.run(main())
