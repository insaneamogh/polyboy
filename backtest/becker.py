"""
Becker dataset loader (400M+ Polymarket + Kalshi trades, MIT licensed).

Dataset: https://github.com/Jon-Becker/prediction-market-analysis
Format: Parquet files in data/polymarket/trades/ and data/kalshi/trades/

Uses DuckDB for memory-efficient queries on 36GB compressed dataset.
Never loads the full dataset into memory — queries are pushed to DuckDB.

Setup:
  git clone https://github.com/Jon-Becker/prediction-market-analysis
  cd prediction-market-analysis && make setup
  (downloads ~36GB, extracts to data/)
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Optional

import duckdb
import pandas as pd

log = logging.getLogger(__name__)

DEFAULT_DATA_DIR = Path("prediction-market-analysis/data")


class BeckerDataset:
    def __init__(self, data_dir: Path = DEFAULT_DATA_DIR):
        self._data_dir = data_dir
        self._poly_trades = data_dir / "polymarket" / "trades"
        self._poly_markets = data_dir / "polymarket" / "markets"
        self._con: Optional[duckdb.DuckDBPyConnection] = None

        if not self._poly_trades.exists():
            log.warning(
                "Becker dataset not found at %s. "
                "Run: git clone https://github.com/Jon-Becker/prediction-market-analysis && cd prediction-market-analysis && make setup",
                data_dir
            )

    def connect(self):
        self._con = duckdb.connect(":memory:")
        log.info("DuckDB connected for Becker dataset")

    def close(self):
        if self._con:
            self._con.close()

    def _ensure_connected(self):
        if not self._con:
            self.connect()

    def get_trades(
        self,
        market_ids: Optional[list[str]] = None,
        min_timestamp: Optional[str] = None,
        max_timestamp: Optional[str] = None,
        limit: int = 100_000,
    ) -> pd.DataFrame:
        """
        Load trades from Parquet files using DuckDB.
        Returns DataFrame with: timestamp, market_id, price, volume, taker_side
        """
        self._ensure_connected()
        parquet_glob = str(self._poly_trades / "*.parquet")

        conditions = []
        if market_ids:
            ids_str = ", ".join(f"'{mid}'" for mid in market_ids)
            conditions.append(f"market_id IN ({ids_str})")
        if min_timestamp:
            conditions.append(f"timestamp >= '{min_timestamp}'")
        if max_timestamp:
            conditions.append(f"timestamp <= '{max_timestamp}'")

        where = f"WHERE {' AND '.join(conditions)}" if conditions else ""

        query = f"""
        SELECT
            timestamp,
            market_id,
            CAST(price AS DOUBLE) as price,
            CAST(size AS DOUBLE) as volume,
            taker_side,
            outcome
        FROM read_parquet('{parquet_glob}')
        {where}
        ORDER BY timestamp
        LIMIT {limit}
        """
        try:
            return self._con.execute(query).fetchdf()
        except Exception as e:
            log.error("Becker query failed: %s", e)
            return pd.DataFrame()

    def get_market_metadata(self, market_id: str) -> Optional[dict]:
        self._ensure_connected()
        parquet_glob = str(self._poly_markets / "*.parquet")
        query = f"""
        SELECT * FROM read_parquet('{parquet_glob}')
        WHERE market_id = '{market_id}'
        LIMIT 1
        """
        try:
            df = self._con.execute(query).fetchdf()
            if df.empty:
                return None
            return df.iloc[0].to_dict()
        except Exception as e:
            log.error("get_market_metadata failed: %s", e)
            return None

    def get_calibration_data(
        self,
        price_bins: list[float] = None,
        min_trades: int = 100,
    ) -> pd.DataFrame:
        """
        Compute empirical calibration data from resolved markets.
        Returns: price_bucket, time_bucket_days, empirical_win_rate, n_trades
        """
        self._ensure_connected()
        if price_bins is None:
            price_bins = [0.01, 0.02, 0.03, 0.05, 0.07, 0.10, 0.15, 0.20, 0.30, 0.50]

        parquet_glob = str(self._poly_trades / "*.parquet")
        bins_sql = ", ".join(str(b) for b in price_bins)

        query = f"""
        WITH binned AS (
            SELECT
                CASE
                    {" ".join(f"WHEN price <= {b} THEN {b}" for b in price_bins)}
                    ELSE 1.0
                END as price_bucket,
                CASE
                    WHEN days_remaining <= 1 THEN '0-1'
                    WHEN days_remaining <= 3 THEN '1-3'
                    WHEN days_remaining <= 7 THEN '3-7'
                    ELSE '7-30'
                END as time_bucket,
                outcome
            FROM read_parquet('{parquet_glob}')
            WHERE outcome IS NOT NULL
              AND taker_side = 'buy'
        )
        SELECT
            price_bucket,
            time_bucket,
            AVG(CAST(outcome = 'yes' AS INT)) as empirical_win_rate,
            COUNT(*) as n_trades
        FROM binned
        GROUP BY price_bucket, time_bucket
        HAVING COUNT(*) >= {min_trades}
        ORDER BY price_bucket, time_bucket
        """
        try:
            return self._con.execute(query).fetchdf()
        except Exception as e:
            log.error("get_calibration_data failed: %s", e)
            return pd.DataFrame()
