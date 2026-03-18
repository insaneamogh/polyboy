"""
In-process uvicorn launcher.
Runs as asyncio.create_task inside main.py — shares the same event loop as the bot.
"""
from __future__ import annotations

import logging

log = logging.getLogger(__name__)

_DEFAULT_HOST = "0.0.0.0"
_DEFAULT_PORT = 8080


async def start_ui_server(state, ws_manager, host: str = _DEFAULT_HOST, port: int = _DEFAULT_PORT):
    """
    Launch FastAPI + uvicorn in the same asyncio event loop as the bot.
    state: BotState singleton
    ws_manager: ConnectionManager singleton
    """
    try:
        import uvicorn
    except ImportError:
        log.error("uvicorn not installed. Run: pip install 'uvicorn[standard]'")
        return

    from ui.backend.app import create_app

    app = create_app(state, ws_manager)
    config = uvicorn.Config(
        app,
        host=host,
        port=port,
        log_level="warning",
        access_log=False,
    )
    server = uvicorn.Server(config)

    log.info("UI server starting at http://%s:%d  (API docs: /docs)", host, port)
    await server.serve()
    log.info("UI server stopped")
