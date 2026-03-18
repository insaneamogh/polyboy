"""
Central configuration — all thresholds, constants, strategy parameters.
Override via environment variables or .env file.
"""
import os
from dotenv import load_dotenv

load_dotenv()

# ─── Polymarket ───────────────────────────────────────────────────────────────
POLY_HOST = os.getenv("POLY_HOST", "https://clob.polymarket.com")
POLY_GAMMA_HOST = "https://gamma-api.polymarket.com"
POLY_WS_HOST = "wss://ws-subscriptions-clob.polymarket.com/ws/"
POLY_PRIVATE_KEY = os.getenv("POLY_PRIVATE_KEY", "")
POLY_API_KEY = os.getenv("POLY_API_KEY", "")
POLY_SECRET = os.getenv("POLY_SECRET", "")
POLY_PASSPHRASE = os.getenv("POLY_PASSPHRASE", "")
POLY_CHAIN_ID = int(os.getenv("POLY_CHAIN_ID", "137"))
POLY_SIGNATURE_TYPE = 0  # EOA

# Tick size for Polymarket CLOB (most markets use 0.01)
POLY_TICK_SIZE = "0.01"

# ─── Binance ──────────────────────────────────────────────────────────────────
BINANCE_API_KEY = os.getenv("BINANCE_API_KEY", "")
BINANCE_SECRET = os.getenv("BINANCE_SECRET", "")
BINANCE_TESTNET = os.getenv("BINANCE_TESTNET", "false").lower() == "true"

# Symbols to track for correlation signals
BINANCE_SYMBOLS = ["BTC/USDT", "ETH/USDT", "SOL/USDT", "BNB/USDT"]

# ─── Anthropic ────────────────────────────────────────────────────────────────
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")

# ─── News search (LLM context enrichment) ─────────────────────────────────────
# Serper.dev Google Search API — 2,500 free queries/month
# Sign up at https://serper.dev and add SERPER_API_KEY to .env
SERPER_API_KEY = os.getenv("SERPER_API_KEY", "")
NEWS_SEARCH_ENABLED = bool(os.getenv("SERPER_API_KEY", ""))
NEWS_SNIPPETS_PER_MARKET = 5      # top-N search result snippets to feed the LLM

LLM_MODEL_FAST = "claude-sonnet-4-6"       # fast signal scanning
LLM_MODEL_DEEP = "claude-opus-4-6"         # deep analysis (use sparingly)
LLM_MAX_TOKENS = 512
LLM_SCAN_INTERVAL_SEC = 1800               # scan markets every 30 min
LLM_MARKETS_PER_SCAN = 20                  # top N by volume
LLM_BATCH_SIZE = 5                         # concurrent LLM calls
LLM_MIN_CONFIDENCE = 0.65                  # below this → skip trade
LLM_MIN_EDGE = 0.08                        # |model_prob - market_price| threshold

# ─── Telegram ─────────────────────────────────────────────────────────────────
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")

# ─── Risk Management ──────────────────────────────────────────────────────────
PAPER_TRADING = os.getenv("PAPER_TRADING", "true").lower() == "true"
MAX_PORTFOLIO_USDC = float(os.getenv("MAX_PORTFOLIO_USDC", "1000"))

# Position limits (bootstrap mode < $1K)
MAX_SINGLE_POSITION_PCT = 0.10      # 10% of portfolio per position
MAX_TOTAL_EXPOSURE_PCT = 0.60       # 60% deployed at once
MAX_CATEGORY_EXPOSURE_PCT = 0.20    # 20% in same event category

# Halt conditions
MAX_DRAWDOWN_PCT = 0.20             # halt if portfolio drops 20% from peak
MAX_DAILY_LOSS_PCT = 0.05           # halt if daily P&L < -5%

# Kelly sizing
KELLY_FRACTION = 0.25               # quarter-Kelly (< 3% chance of halving)
KELLY_MIN_EDGE = 0.03               # minimum edge to size into a trade
KELLY_MAX_F = 0.10                  # hard cap on f* regardless of formula

# Terminal decay: scale positions as expiry approaches
# Position(t) = Initial * sqrt(T_remaining / T_initial)
TERMINAL_DECAY_ENABLED = True
TERMINAL_DECAY_THRESHOLD_DAYS = 3   # start decaying when < 3 days left

# ─── Longshot Strategy ────────────────────────────────────────────────────────
LONGSHOT_MAX_PRICE = 0.15           # only target contracts priced below this
LONGSHOT_MIN_VOLUME = 500           # min 24h volume in USDC
LONGSHOT_MIN_MISPRICING = 0.005     # |M(p,t)| absolute floor; also requires 15% relative mispricing
LONGSHOT_SCAN_INTERVAL_SEC = 300    # every 5 min
LONGSHOT_ORDER_TIMEOUT_SEC = 1800   # cancel unfilled orders after 30 min
LONGSHOT_MIN_DAYS_TO_EXPIRY = 1.0   # skip markets expiring in < 1 day

# ─── Arbitrage Strategy ───────────────────────────────────────────────────────
ARB_MIN_GAP = 0.015                 # minimum arb gap to be profitable after gas
ARB_SCAN_INTERVAL_SEC = 60          # every 60 seconds
ARB_MIN_POSITION_USDC = 50          # minimum position to make arb worthwhile

# ─── Random Forest Model ──────────────────────────────────────────────────────
RF_MODEL_PATH = "models/rf_model.joblib"
RF_N_ESTIMATORS = 200
RF_MIN_PROB = 0.70                  # only signal when RF confidence >= 70%
RF_ENTRY_THRESHOLD = 0.50           # buy when market_price <= model_prob * 0.5
RF_EXIT_THRESHOLD = 0.90            # sell when market_price >= model_prob * 0.9

# ─── Binance Correlation Strategy ────────────────────────────────────────────
BINANCE_RETURN_WINDOW_MIN = 30      # rolling window for return calculation
BINANCE_MOVE_THRESHOLD = 0.03       # 3% move triggers signal check
BINANCE_LAG_THRESHOLD = 0.02        # Polymarket must lag by 2%+ to trade
BINANCE_SCAN_INTERVAL_SEC = 60      # check every 1 min
BINANCE_HEDGE_FRACTION = 0.30       # fraction of position notional to hedge

# ─── Order Flow (OFI) ────────────────────────────────────────────────────────
OFI_DEPTH_LEVELS = 5                # use top-5 bid/ask levels
OFI_BULLISH_THRESHOLD = 0.65        # OFI > 0.65 → bullish
OFI_BEARISH_THRESHOLD = -0.65       # OFI < -0.65 → bearish
OFI_SKIP_THRESHOLD = 0.75           # OFI this strong AGAINST our direction → skip

# ─── Monitoring ───────────────────────────────────────────────────────────────
DASHBOARD_REFRESH_SEC = 5
ALERT_MIN_FILL_USDC = 10.0          # alert on fills > $10
ALERT_DRAWDOWN_WARNING_PCT = 0.10   # alert at 10% drawdown

# ─── Gamma API market filters ─────────────────────────────────────────────────
GAMMA_DEFAULT_LIMIT = 100
GAMMA_MIN_VOLUME_24H = 1000         # skip illiquid markets
GAMMA_MIN_LIQUIDITY = 500
