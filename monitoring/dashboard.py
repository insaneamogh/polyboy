"""
Rich terminal dashboard.
Shows: portfolio value, daily P&L, Sharpe (rolling), positions table, signal feed.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone

from rich.console import Console
from rich.layout import Layout
from rich.live import Live
from rich.panel import Panel
from rich.table import Table
from rich.text import Text
from rich import box

from execution.order_tracker import OrderTracker
from sizing.risk import get_risk_summary
from config.settings import DASHBOARD_REFRESH_SEC, MAX_PORTFOLIO_USDC, PAPER_TRADING

log = logging.getLogger(__name__)
console = Console()


def _make_header(tracker: OrderTracker, portfolio_usdc: float) -> Panel:
    deployed = tracker.total_deployed_usdc()
    realized_pnl = tracker.total_realized_pnl()
    win_rate = tracker.win_rate()
    risk = get_risk_summary()

    mode = "[bold red]PAPER[/]" if PAPER_TRADING else "[bold green]LIVE[/]"
    halted = " [bold red]⚠ HALTED[/]" if risk["halted"] else ""

    pnl_color = "green" if realized_pnl >= 0 else "red"
    pnl_text = f"[{pnl_color}]${realized_pnl:+.2f}[/]"

    summary = (
        f"{mode}{halted}  |  "
        f"Portfolio: [bold]${portfolio_usdc:.2f}[/]  |  "
        f"Deployed: [yellow]${deployed:.2f}[/] ({deployed/portfolio_usdc:.0%})  |  "
        f"Realized P&L: {pnl_text}  |  "
        f"Win rate: {win_rate:.1%}  |  "
        f"Trades: {len(tracker.closed_trades)}"
    )
    return Panel(summary, title=f"[bold cyan]POLYBOT[/]  {datetime.now(timezone.utc).strftime('%H:%M:%S UTC')}", border_style="cyan")


def _make_positions_table(tracker: OrderTracker) -> Table:
    table = Table(box=box.SIMPLE_HEAD, show_header=True, header_style="bold magenta")
    table.add_column("Market", max_width=35)
    table.add_column("Dir", width=4)
    table.add_column("Strategy", width=14)
    table.add_column("Entry", width=7, justify="right")
    table.add_column("Current", width=7, justify="right")
    table.add_column("P&L", width=10, justify="right")
    table.add_column("Size $", width=7, justify="right")

    for mid, pos in tracker.positions.items():
        pnl = pos.unrealized_pnl
        pnl_pct = pos.unrealized_pnl_pct
        color = "green" if pnl >= 0 else "red"
        table.add_row(
            mid[:35],
            f"[cyan]{pos.direction}[/]",
            pos.strategy,
            f"{pos.entry_price:.3f}",
            f"{pos.current_price:.3f}",
            f"[{color}]{pnl:+.2f} ({pnl_pct:+.1%})[/]",
            f"{pos.size_usdc:.0f}",
        )
    return table


def _make_recent_trades(tracker: OrderTracker, n: int = 5) -> Table:
    table = Table(box=box.SIMPLE_HEAD, show_header=True, header_style="bold blue")
    table.add_column("Market", max_width=30)
    table.add_column("Dir", width=4)
    table.add_column("Entry", width=7, justify="right")
    table.add_column("Exit", width=7, justify="right")
    table.add_column("P&L", width=10, justify="right")
    table.add_column("Reason", width=10)

    for trade in reversed(tracker.closed_trades[-n:]):
        color = "green" if trade.realized_pnl >= 0 else "red"
        table.add_row(
            trade.market_id[:30],
            trade.direction,
            f"{trade.entry_price:.3f}",
            f"{trade.exit_price:.3f}",
            f"[{color}]{trade.realized_pnl:+.2f}[/]",
            trade.exit_reason,
        )
    return table


class Dashboard:
    def __init__(self, tracker: OrderTracker, get_portfolio_usdc):
        self._tracker = tracker
        self._get_portfolio = get_portfolio_usdc
        self._running = False

    async def run(self):
        self._running = True
        with Live(console=console, refresh_per_second=1, screen=True) as live:
            while self._running:
                try:
                    portfolio = self._get_portfolio()
                    layout = Layout()
                    layout.split_column(
                        Layout(name="header", size=3),
                        Layout(name="body"),
                        Layout(name="footer", size=10),
                    )
                    layout["header"].update(_make_header(self._tracker, portfolio))
                    layout["body"].update(
                        Panel(_make_positions_table(self._tracker), title="[bold]Open Positions[/]", border_style="yellow")
                    )
                    layout["footer"].update(
                        Panel(_make_recent_trades(self._tracker), title="[bold]Recent Trades[/]", border_style="blue")
                    )
                    live.update(layout)
                except asyncio.CancelledError:
                    break
                except Exception as e:
                    log.error("Dashboard error: %s", e)
                await asyncio.sleep(DASHBOARD_REFRESH_SEC)

    def stop(self):
        self._running = False
