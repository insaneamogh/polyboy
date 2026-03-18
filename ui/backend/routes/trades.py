"""GET /api/trades — last N closed trades."""
from fastapi import APIRouter, Query
from ui.backend.state import bot_state

router = APIRouter()


@router.get("/trades")
async def get_trades(limit: int = Query(default=50, ge=1, le=500)):
    return bot_state.get_trades_json(limit=limit)
