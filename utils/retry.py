"""
Exponential backoff retry utility for async callables.

Usage:
    from utils.retry import retry_async

    result = await retry_async(
        lambda: some_api_call(),
        max_attempts=3,
        initial_delay=1.0,
        label="binance_order",
    )
"""
from __future__ import annotations

import asyncio
import logging
from typing import Callable, Awaitable, TypeVar

log = logging.getLogger(__name__)

T = TypeVar("T")


async def retry_async(
    coro_fn: Callable[[], Awaitable[T]],
    max_attempts: int = 3,
    initial_delay: float = 1.0,
    backoff: float = 2.0,
    jitter: float = 0.1,
    exceptions: tuple = (Exception,),
    label: str = "",
) -> T | None:
    """
    Retry an async callable with exponential backoff + jitter.

    Args:
        coro_fn:        Zero-arg callable that returns an awaitable
        max_attempts:   Total number of tries (default 3)
        initial_delay:  Seconds before first retry (default 1s)
        backoff:        Multiplier per retry (default 2× → 1s, 2s, 4s…)
        jitter:         Random fraction added to delay to avoid thundering herd
        exceptions:     Tuple of exception types to catch and retry
        label:          String printed in logs for easy debugging

    Returns:
        Result of coro_fn on success, None if all attempts fail.
    """
    import random

    delay = initial_delay
    for attempt in range(1, max_attempts + 1):
        try:
            return await coro_fn()
        except exceptions as exc:
            if attempt == max_attempts:
                log.error(
                    "retry_async [%s] exhausted %d attempts. Last error: %s",
                    label, max_attempts, exc,
                )
                return None
            sleep_time = delay * (1 + random.uniform(-jitter, jitter))
            log.warning(
                "retry_async [%s] attempt %d/%d failed: %s — retrying in %.1fs",
                label, attempt, max_attempts, exc, sleep_time,
            )
            await asyncio.sleep(sleep_time)
            delay *= backoff
    return None
