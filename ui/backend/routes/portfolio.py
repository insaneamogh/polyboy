"""GET /api/portfolio — portfolio summary + equity history."""
from fastapi import APIRouter
from ui.backend.state import bot_state

router = APIRouter()


@router.get("/portfolio")
async def get_portfolio():
    return bot_state.get_portfolio_payload()
