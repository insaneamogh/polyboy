"""GET /api/risk — current risk state enriched with computed pct fields."""
from fastapi import APIRouter
from ui.backend.state import bot_state

router = APIRouter()


@router.get("/risk")
async def get_risk():
    try:
        from sizing.risk import get_risk_summary
        risk = get_risk_summary()

        # Enrich with computed percentage fields
        portfolio = bot_state.get_portfolio()
        peak = risk.get("portfolio_peak", portfolio) or portfolio
        daily_start = risk.get("daily_start", portfolio) or portfolio

        current_drawdown = (peak - portfolio) / peak if peak > 0 else 0.0
        daily_pnl_pct = (portfolio - daily_start) / daily_start if daily_start > 0 else 0.0

        total_exposure = 0.0
        if bot_state.tracker:
            deployed = bot_state.tracker.total_deployed_usdc()
            total_exposure = deployed / portfolio if portfolio > 0 else 0.0

        return {
            "halted": risk.get("halted", False),
            "halt_reason": risk.get("halt_reason", ""),
            "portfolio_peak": peak,
            "daily_start_value": daily_start,
            "current_drawdown_pct": current_drawdown,
            "daily_pnl_pct": daily_pnl_pct,
            "total_exposure_pct": total_exposure,
        }
    except Exception as exc:
        return {"error": str(exc), "halted": False, "halt_reason": str(exc),
                "portfolio_peak": 0, "daily_start_value": 0,
                "current_drawdown_pct": 0, "daily_pnl_pct": 0, "total_exposure_pct": 0}
