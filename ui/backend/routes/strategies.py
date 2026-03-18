"""
GET  /api/strategies           — list all strategies with running status
POST /api/strategies/{name}/toggle — start or stop a named strategy
POST /api/strategies/halt-all  — emergency halt: stop all strategies
"""
from fastapi import APIRouter, HTTPException
from ui.backend.state import bot_state

router = APIRouter()


@router.get("/strategies")
async def get_strategies():
    return bot_state.get_strategies_json()


@router.post("/strategies/{name}/toggle")
async def toggle_strategy(name: str):
    result = await bot_state.toggle_strategy(name)
    if "error" in result:
        raise HTTPException(status_code=404, detail=result["error"])
    return result


@router.post("/strategies/halt-all")
async def halt_all():
    """Emergency halt: stop every running strategy."""
    results = []
    for name in list(bot_state.strategies.keys()):
        strategy = bot_state.strategies[name]
        task = bot_state._strategy_tasks.get(name)
        if task and not task.done():
            strategy.stop()
            task.cancel()
            bot_state._strategy_tasks.pop(name, None)
            results.append({"name": name, "running": False})
        else:
            results.append({"name": name, "running": False})
    return {"halted": results}
