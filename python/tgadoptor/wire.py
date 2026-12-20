# SPDX-License-Identifier: MIT OR Apache-2.0

import asyncio
import contextlib
import itertools

from .faults import Fatal, Net


class CbWire:
    """upload.getFile over cbgram's media sessions, several connections per DC."""

    def __init__(self, client, pool: int = 4):
        self.client = client
        self.size = max(1, pool)
        self.pools = {}
        self.turn = itertools.count()
        self.lock = asyncio.Lock()
        self.stack = contextlib.AsyncExitStack()

    async def sessions(self, dc: int) -> list:
        got = self.pools.get(dc)
        if got:
            return got
        async with self.lock:
            got = self.pools.get(dc)
            if got:
                return got
            task = await self.stack.enter_async_context(
                self.client._media_pool(dc, self.size)
            )
            got = await task
            if not got:
                raise Net(f"no media session for DC{dc}")
            self.pools[dc] = got
            return got

    async def get(self, dc: int, location, offset: int, limit: int) -> bytes:
        from pyrogram import raw
        from pyrogram.session import Session

        pool = await self.sessions(dc)
        session = pool[next(self.turn) % len(pool)]
        res = await session.invoke(
            raw.functions.upload.GetFile(location=location, offset=offset, limit=limit),
            timeout=Session.MEDIA_WAIT_TIMEOUT,
            sleep_threshold=0,
        )
        if isinstance(res, raw.types.upload.File):
            return res.bytes
        raise Fatal("the file is on a CDN, which is not supported")

    async def aclose(self):
        await self.stack.aclose()
