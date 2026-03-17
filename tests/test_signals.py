"""
Tests for all signal modules.
Run: python -m pytest tests/ -v
"""
import pytest
from datetime import datetime, timezone, timedelta
from unittest.mock import MagicMock, patch


# ─── Helpers ──────────────────────────────────────────────────────────────────

def make_market(
    yes_price=0.50,
    no_price=None,
    days_to_expiry=7,
    volume_24h=5000,
    liquidity=2000,
    category="other",
    market_id="test-id",
    question="Will X happen?",
    yes_token="yes_tok",
    no_token="no_tok",
):
    from data.polymarket.gamma import Market
    if no_price is None:
        no_price = round(1.0 - yes_price, 4)
    end = datetime.now(timezone.utc) + timedelta(days=days_to_expiry)
    return Market(
        id=market_id,
        question=question,
        slug="test-slug",
        end_date=end,
        yes_token_id=yes_token,
        no_token_id=no_token,
        yes_price=yes_price,
        no_price=no_price,
        volume_24h=volume_24h,
        liquidity=liquidity,
        category=category,
        active=True,
        closed=False,
        resolved=False,
    )


# ─── Test: SignalResult ────────────────────────────────────────────────────────

class TestSignalResult:
    def test_strong_signal(self):
        from signals.base import SignalResult, SignalStrength
        sig = SignalResult("m", "t", "YES", 0.75, 0.50, 0.25, 0.80, "test")
        assert sig.strength == SignalStrength.STRONG
        assert sig.is_actionable

    def test_weak_signal(self):
        from signals.base import SignalResult, SignalStrength
        sig = SignalResult("m", "t", "YES", 0.53, 0.50, 0.03, 0.60, "test")
        assert sig.strength == SignalStrength.WEAK

    def test_not_actionable_low_confidence(self):
        from signals.base import SignalResult
        sig = SignalResult("m", "t", "YES", 0.70, 0.50, 0.20, 0.30, "test")
        assert not sig.is_actionable   # confidence too low

    def test_not_actionable_small_edge(self):
        from signals.base import SignalResult
        sig = SignalResult("m", "t", "YES", 0.52, 0.50, 0.02, 0.80, "test")
        assert not sig.is_actionable   # edge < 3%

    def test_expected_value(self):
        from signals.base import SignalResult
        sig = SignalResult("m", "t", "YES", 0.70, 0.50, 0.20, 0.80, "test")
        assert abs(sig.expected_value - 0.20) < 1e-9


# ─── Test: Calibration surface ────────────────────────────────────────────────

class TestCalibration:
    def test_longshot_always_overpriced(self):
        """For all low-price contracts, empirical win rate < market price."""
        from signals.longshot import mispricing
        for price in [0.01, 0.02, 0.03, 0.05, 0.07, 0.10, 0.15]:
            for days in [0.5, 2.0, 5.0, 20.0]:
                m = mispricing(price, days)
                assert m < 0, f"Expected m<0 for price={price}, days={days}, got {m}"

    def test_mispricing_grows_with_distance_from_resolution(self):
        """Longshot bias is stronger far from resolution."""
        from signals.longshot import mispricing
        m_near = mispricing(0.05, 1.0)
        m_far = mispricing(0.05, 20.0)
        assert m_far < m_near, f"Expected farther = more overpriced: m_near={m_near}, m_far={m_far}"

    def test_signal_generated_for_overpriced_longshot(self):
        from signals.longshot import generate_longshot_signal
        m = make_market(yes_price=0.05, days_to_expiry=20, volume_24h=5000)
        sig = generate_longshot_signal(m)
        assert sig is not None
        assert sig.direction == "NO"
        assert sig.edge > 0
        assert sig.confidence > 0.5

    def test_no_signal_above_price_threshold(self):
        from signals.longshot import generate_longshot_signal
        m = make_market(yes_price=0.20, days_to_expiry=5)
        sig = generate_longshot_signal(m)
        assert sig is None

    def test_no_signal_low_volume(self):
        from signals.longshot import generate_longshot_signal
        m = make_market(yes_price=0.05, days_to_expiry=10, volume_24h=100)
        sig = generate_longshot_signal(m)
        assert sig is None

    def test_no_signal_closed_market(self):
        from signals.longshot import generate_longshot_signal
        from data.polymarket.gamma import Market
        end = datetime.now(timezone.utc) + timedelta(days=2)
        m = Market("id","Q?","s", end, "y","n", 0.05, 0.95, 5000, 2000, "other", False, True, False)
        sig = generate_longshot_signal(m)
        assert sig is None


# ─── Test: Arbitrage ─────────────────────────────────────────────────────────

class TestArbitrage:
    def test_arb_opportunity_detected(self):
        from signals.arbitrage import check_binary_arb
        # YES=0.42, NO=0.54 → sum=0.96, gap=0.04
        m = make_market(yes_price=0.42, no_price=0.54)
        arb = check_binary_arb(m)
        assert arb is not None
        assert abs(arb.arb_gap - 0.04) < 1e-9
        assert arb.direction == "BUY_BOTH"
        assert arb.is_profitable

    def test_no_arb_when_prices_sum_to_one(self):
        from signals.arbitrage import check_binary_arb
        m = make_market(yes_price=0.50, no_price=0.50)
        arb = check_binary_arb(m)
        assert arb is None

    def test_arb_gap_below_threshold_no_signal(self):
        from signals.arbitrage import check_binary_arb
        # Gap = 0.005 < ARB_MIN_GAP=0.015
        m = make_market(yes_price=0.49, no_price=0.505)
        arb = check_binary_arb(m)
        assert arb is None

    def test_arb_to_signals_produces_two_legs(self):
        from signals.arbitrage import check_binary_arb, arb_to_signals
        m = make_market(yes_price=0.42, no_price=0.54)
        arb = check_binary_arb(m)
        signals = arb_to_signals(arb)
        assert len(signals) == 2
        directions = {s.direction for s in signals}
        assert directions == {"YES", "NO"}

    def test_arb_signals_have_max_confidence(self):
        from signals.arbitrage import check_binary_arb, arb_to_signals
        m = make_market(yes_price=0.42, no_price=0.54)
        arb = check_binary_arb(m)
        for sig in arb_to_signals(arb):
            assert sig.confidence == 0.99
            assert sig.strategy == "arbitrage"


# ─── Test: Order Flow Imbalance ───────────────────────────────────────────────

class TestOrderFlow:
    def test_high_ofi_bullish(self):
        from signals.order_flow import compute_ofi, ofi_signal
        bids = [(0.50, 100), (0.49, 80), (0.48, 60), (0.47, 40), (0.46, 20)]
        asks = [(0.51, 5), (0.52, 3), (0.53, 2), (0.54, 2), (0.55, 1)]
        ofi = compute_ofi(bids, asks)
        assert ofi > 0.65
        sig = ofi_signal("mid", "yes_tok", 0.50, bids, asks)
        assert sig is not None
        assert sig.direction == "YES"

    def test_balanced_book_no_signal(self):
        from signals.order_flow import compute_ofi, ofi_signal
        bids = [(0.50, 50), (0.49, 40), (0.48, 30)]
        asks = [(0.51, 50), (0.52, 40), (0.53, 30)]
        ofi = compute_ofi(bids, asks)
        assert abs(ofi) < 0.1
        sig = ofi_signal("mid", "yes_tok", 0.50, bids, asks)
        assert sig is None

    def test_empty_book_ofi_zero(self):
        from signals.order_flow import compute_ofi
        assert compute_ofi([], []) == 0.0

    def test_bearish_ofi(self):
        from signals.order_flow import compute_ofi
        bids = [(0.50, 2), (0.49, 1)]
        asks = [(0.51, 100), (0.52, 80)]
        ofi = compute_ofi(bids, asks)
        assert ofi < -0.65


# ─── Test: Kelly Sizing ───────────────────────────────────────────────────────

class TestKelly:
    def test_full_kelly_formula(self):
        from sizing.kelly import full_kelly
        # f* = (b*p - q) / b where b = (1-0.5)/0.5 = 1, p=0.75, q=0.25
        f = full_kelly(model_prob=0.75, market_price=0.50)
        assert abs(f - 0.50) < 1e-9

    def test_full_kelly_no_edge(self):
        from sizing.kelly import full_kelly
        f = full_kelly(model_prob=0.50, market_price=0.50)
        assert f == 0.0

    def test_kelly_returns_zero_for_negative_edge(self):
        from sizing.kelly import full_kelly
        f = full_kelly(model_prob=0.30, market_price=0.50)
        assert f == 0.0

    def test_compute_sizing_returns_none_below_min_edge(self):
        from sizing.kelly import compute_sizing
        result = compute_sizing(0.52, 0.50, "llm_claude", 1000.0)
        assert result is None  # edge 0.02 < KELLY_MIN_EDGE 0.03

    def test_compute_sizing_respects_max_position(self):
        from sizing.kelly import compute_sizing
        result = compute_sizing(0.90, 0.20, "llm_claude", 1000.0)
        assert result is not None
        assert result.position_usdc <= 100.0  # max 10% of $1000

    def test_compute_sizing_applies_quarter_kelly(self):
        from sizing.kelly import compute_sizing, KELLY_FRACTION
        result = compute_sizing(0.75, 0.50, "arbitrage", 1000.0)
        assert result is not None
        assert result.final_fraction <= result.adjusted_kelly

    def test_terminal_decay(self):
        from sizing.kelly import terminal_decay_factor
        import numpy as np
        factor_3d = terminal_decay_factor(3, 30)
        factor_1d = terminal_decay_factor(1, 30)
        assert factor_3d < 1.0
        assert factor_1d < factor_3d  # less time = more decay
        assert abs(factor_3d - np.sqrt(3/30)) < 1e-9

    def test_monte_carlo_returns_valid_drawdowns(self):
        from sizing.kelly import monte_carlo_drawdown
        import numpy as np
        edges = np.array([0.05, 0.04, 0.06, 0.03, 0.07, 0.05])
        median_dd, p95_dd = monte_carlo_drawdown(edges, n_trades=20, n_simulations=1000)
        assert 0 <= median_dd <= 1
        assert 0 <= p95_dd <= 1
        assert p95_dd >= median_dd


# ─── Test: Risk Manager ───────────────────────────────────────────────────────

class TestRisk:
    def setup_method(self):
        """Reset risk state before each test."""
        from sizing import risk
        risk._state.trading_halted = False
        risk._state.halt_reason = ""
        risk._state.portfolio_peak = 1000.0
        risk._state.daily_start_value = 1000.0

    def test_drawdown_halt_triggered(self):
        from sizing.risk import update_portfolio_value, is_halted
        update_portfolio_value(750.0)  # 25% drawdown > 20% limit
        assert is_halted()

    def test_daily_loss_halt_triggered(self):
        from sizing.risk import update_portfolio_value, is_halted
        from sizing import risk
        risk._state.daily_start_value = 1000.0
        update_portfolio_value(940.0)  # 6% daily loss > 5% limit
        assert is_halted()

    def test_no_halt_within_limits(self):
        from sizing.risk import update_portfolio_value, is_halted
        from sizing import risk
        # Set daily_start close to current value to avoid daily-loss trigger
        risk._state.daily_start_value = 860.0
        update_portfolio_value(850.0)  # 15% drawdown < 20%, daily loss 1.2% < 5%
        assert not is_halted()

    def test_position_blocked_when_halted(self):
        from sizing.risk import update_portfolio_value, check_position_allowed
        update_portfolio_value(750.0)  # triggers halt
        allowed, reason = check_position_allowed(50, 750, {}, "crypto")
        assert not allowed

    def test_position_blocked_excess_exposure(self):
        from sizing.risk import check_position_allowed
        positions = {f"m{i}": {"usdc": 100, "category": "other"} for i in range(6)}
        # 6 * $100 = $600 deployed, adding $50 = $650 > 60% of $1000
        allowed, reason = check_position_allowed(50, 1000, positions, "other")
        assert not allowed

    def test_category_limit_enforced(self):
        from sizing.risk import check_position_allowed
        # $150 already in crypto, trying to add $100 → $250 > 20% of $1000
        positions = {"m1": {"usdc": 150, "category": "crypto"}}
        allowed, reason = check_position_allowed(100, 1000, positions, "crypto")
        assert not allowed

    def test_terminal_decay_applied(self):
        from sizing.risk import adjust_for_terminal_decay
        reduced = adjust_for_terminal_decay(100.0, days_remaining=1.0, days_initial=30.0)
        assert reduced < 100.0

    def test_terminal_decay_not_applied_far_from_expiry(self):
        from sizing.risk import adjust_for_terminal_decay
        full = adjust_for_terminal_decay(100.0, days_remaining=10.0, days_initial=30.0)
        assert full == 100.0  # days_remaining > TERMINAL_DECAY_THRESHOLD_DAYS=3


# ─── Test: Order Tracker ─────────────────────────────────────────────────────

class TestOrderTracker:
    def test_open_and_close_position(self):
        from execution.order_tracker import OrderTracker
        tracker = OrderTracker()
        pos = tracker.open_position("m1", "tok1", "YES", "test", 0.40, 100.0)
        assert "m1" in tracker.positions
        assert pos.size_shares == pytest.approx(250.0, rel=1e-3)

        trade = tracker.close_position("m1", 0.60, "target")
        assert trade is not None
        assert trade.realized_pnl == pytest.approx((0.60 - 0.40) * 250.0, rel=1e-3)
        assert "m1" not in tracker.positions

    def test_win_rate(self):
        from execution.order_tracker import OrderTracker
        tracker = OrderTracker()
        tracker.open_position("m1", "t1", "YES", "test", 0.40, 50.0)
        tracker.open_position("m2", "t2", "YES", "test", 0.60, 50.0)
        tracker.close_position("m1", 0.70, "target")   # win
        tracker.close_position("m2", 0.30, "stop")     # loss
        assert tracker.win_rate() == 0.50

    def test_total_deployed(self):
        from execution.order_tracker import OrderTracker
        tracker = OrderTracker()
        tracker.open_position("m1", "t1", "YES", "test", 0.50, 100.0)
        tracker.open_position("m2", "t2", "NO", "test", 0.50, 75.0)
        assert tracker.total_deployed_usdc() == 175.0

    def test_mae_mfe_tracked(self):
        from execution.order_tracker import OrderTracker
        tracker = OrderTracker()
        tracker.open_position("m1", "t1", "YES", "test", 0.50, 100.0)
        tracker.update_prices({"m1": 0.30})   # adverse move
        tracker.update_prices({"m1": 0.80})   # favorable move
        pos = tracker.positions["m1"]
        assert pos.max_adverse_excursion < 0    # loss recorded
        assert pos.max_favorable_excursion > 0  # gain recorded


# ─── Test: Backtest metrics ───────────────────────────────────────────────────

class TestMetrics:
    def test_empty_trades(self):
        from backtest.metrics import compute_metrics
        m = compute_metrics([])
        assert m.total_trades == 0

    def test_all_wins(self):
        from backtest.metrics import compute_metrics
        trades = [
            {"entry_price": 0.40, "exit_price": 0.70, "model_prob": 0.70, "size_usdc": 100}
            for _ in range(10)
        ]
        m = compute_metrics(trades, 1000)
        assert m.win_rate == 1.0
        assert m.total_return_pct > 0

    def test_sharpe_positive_for_good_trades(self):
        from backtest.metrics import compute_metrics
        trades = [
            {"entry_price": 0.40, "exit_price": 0.65, "model_prob": 0.65, "size_usdc": 50}
            for _ in range(20)
        ]
        m = compute_metrics(trades, 1000)
        assert m.sharpe_ratio > 0

    def test_max_drawdown_computed(self):
        from backtest.metrics import compute_metrics
        # Alternating wins and losses
        trades = []
        for i in range(20):
            if i % 3 == 0:
                trades.append({"entry_price": 0.50, "exit_price": 0.20, "model_prob": 0.60, "size_usdc": 100})
            else:
                trades.append({"entry_price": 0.40, "exit_price": 0.70, "model_prob": 0.70, "size_usdc": 100})
        m = compute_metrics(trades, 1000)
        assert 0 < m.max_drawdown <= 1.0


# ─── Test: Gamma API (public, no auth) ───────────────────────────────────────

class TestGammaAPI:
    def test_market_days_to_expiry(self):
        from data.polymarket.gamma import Market
        future = datetime.now(timezone.utc) + timedelta(days=5)
        m = Market("id","Q?","s", future, "y","n", 0.5, 0.5, 0, 0, "", True, False, False)
        assert abs(m.days_to_expiry - 5.0) < 0.1

    def test_market_from_raw(self):
        from data.polymarket.gamma import Market
        raw = {
            "id": "abc",
            "question": "Will it rain?",
            "slug": "rain",
            "endDateIso": "2030-01-01T00:00:00Z",
            "clobTokenIds": ["tok_yes", "tok_no"],
            "outcomePrices": ["0.65", "0.35"],
            "volume24hr": 10000,
            "liquidity": 5000,
            "category": "weather",
            "active": True,
            "closed": False,
            "resolved": False,
        }
        m = Market.from_raw(raw)
        assert m.yes_price == 0.65
        assert m.no_price == 0.35
        assert m.yes_token_id == "tok_yes"
        assert m.volume_24h == 10000


# ─── Test: Binance Correlation Signal ─────────────────────────────────────────

class TestBinanceCorr:
    def test_match_btc_market(self):
        from signals.binance_corr import match_market_to_symbol
        m = make_market(question="Will BTC exceed $100K by end of year?")
        match = match_market_to_symbol(m)
        assert match is not None
        assert match.symbol == "BTC/USDT"

    def test_match_eth_market(self):
        from signals.binance_corr import match_market_to_symbol
        m = make_market(question="Will Ethereum reach $5000?")
        match = match_market_to_symbol(m)
        assert match is not None
        assert match.symbol == "ETH/USDT"

    def test_no_match_non_crypto(self):
        from signals.binance_corr import match_market_to_symbol
        m = make_market(question="Will it rain in New York tomorrow?")
        match = match_market_to_symbol(m)
        assert match is None

    def test_parse_strike_price(self):
        from signals.binance_corr import _parse_strike
        assert _parse_strike("Will BTC exceed $90,000?") == 90000.0
        assert _parse_strike("Will ETH reach $5000") == 5000.0
        assert _parse_strike("Will BTC hit $100k?") == 100000.0

    def test_no_signal_below_move_threshold(self):
        from signals.binance_corr import match_market_to_symbol, generate_binance_signal
        m = make_market(question="Will BTC exceed $90000?", yes_price=0.50)
        match = match_market_to_symbol(m)
        # Small return below threshold
        sig = generate_binance_signal(match, binance_return=0.005, current_price=85000)
        assert sig is None
