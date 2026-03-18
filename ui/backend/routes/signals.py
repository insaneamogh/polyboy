"""GET /api/signals — last 100 signals from buffer."""
from fastapi import APIRouter
from ui.backend.state import bot_state

router = APIRouter()


@router.get("/signals")
async def get_signals():
    return bot_state.get_signals_json()
