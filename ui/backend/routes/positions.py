"""GET /api/positions — all open positions."""
from fastapi import APIRouter
from ui.backend.state import bot_state

router = APIRouter()


@router.get("/positions")
async def get_positions():
    return bot_state.get_positions_json()
