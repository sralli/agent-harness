"""What keeps a long event stream alive on the way to the browser."""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import AsyncIterator

HEARTBEAT_SECONDS = 15.0
HEARTBEAT = ": keep-alive\n\n"  # an SSE comment: clients ignore it, proxies see traffic
STREAM_HEADERS = {
    "Cache-Control": "no-cache, no-transform",
    "X-Accel-Buffering": "no",  # nginx and similar proxies must not hold the stream back
    "Connection": "keep-alive",
}


async def with_heartbeat(frames: AsyncIterator[str], interval: float) -> AsyncIterator[str]:
    """`frames`, with a comment frame whenever `interval` seconds pass without one. Closing this
    stream (the client went away) closes `frames`, which stops the run's work."""
    waiting = asyncio.ensure_future(anext(frames))
    try:
        while True:
            done, _ = await asyncio.wait({waiting}, timeout=interval)
            if not done:
                yield HEARTBEAT
                continue
            try:
                frame = waiting.result()
            except StopAsyncIteration:
                return
            yield frame
            waiting = asyncio.ensure_future(anext(frames))
    finally:
        waiting.cancel()
        with contextlib.suppress(asyncio.CancelledError, StopAsyncIteration, Exception):
            await waiting
        await frames.aclose()  # type: ignore[attr-defined]
