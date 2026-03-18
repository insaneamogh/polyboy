"""GET /api/markets — top active Polymarket markets from Gamma API."""
from fastapi import APIRouter, Query

router = APIRouter()


@router.get("/markets")
async def get_markets(limit: int = Query(default=20, ge=1, le=100)):
    try:
        from data.polymarket.gamma import get_active_markets
        markets = get_active_markets(limit=limit)
        return [
            {
                "market_id": m.market_id,
                "question": m.question,
                "yes_price": m.yes_price,
                "no_price": m.no_price,
                "volume_24h": m.volume_24h,
                "liquidity": m.liquidity,
                "end_date": m.end_date.isoformat() if m.end_date else None,
                "days_to_expiry": m.days_to_expiry,
                "category": m.category,
            }
            for m in markets
        ]
    except Exception as exc:
        return {"error": str(exc)}
