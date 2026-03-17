"""
Run full backtest and print metrics report.
Usage: python scripts/backtest_run.py [--strategy longshot_bias]
"""
import sys
import os
import argparse
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

import logging
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger(__name__)


def run_backtest(strategy: str = "longshot_bias", sample_size: int = 100_000):
    from backtest.becker import BeckerDataset
    from backtest.engine import BacktestEngine

    log.info("Loading Becker dataset...")
    ds = BeckerDataset()
    ds.connect()
    df = ds.get_trades(limit=sample_size)
    ds.close()

    if df.empty:
        log.error("No data loaded. Download Becker dataset first.")
        log.error("  git clone https://github.com/Jon-Becker/prediction-market-analysis")
        log.error("  cd prediction-market-analysis && make setup")
        return

    log.info("Running backtest [strategy=%s] on %d trades...", strategy, len(df))
    engine = BacktestEngine(initial_capital=1000.0, strategy=strategy)
    metrics = engine.run(df)
    metrics.print_report()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--strategy", default="longshot_bias")
    parser.add_argument("--sample", type=int, default=100_000)
    args = parser.parse_args()
    run_backtest(args.strategy, args.sample)
