# SPDX-License-Identifier: MIT OR Apache-2.0

import asyncio
from dataclasses import replace

from .faults import Stale
from .judge import judge


class TgFetch:
    """Aligned reads that repair their own state: a moved file switches DC, an
    expired reference is looked up again once for all callers."""

    def __init__(self, wire, find, target):
        self.wire, self.find, self.target = wire, find, target
        self.gen = 0
        self.moved = None
        self.turn = asyncio.Lock()

    async def __call__(self, offset: int, limit: int) -> bytes:
        gen, target = self.gen, self.target
        try:
            return await self.wire.get(target.dc, target.location, offset, limit)
        except Exception as e:
            verdict = judge(e)
        if verdict.kind == "moved":
            self.moved = verdict.arg
            self.target = replace(self.target, dc=verdict.arg)
            raise Stale()
        if verdict.kind == "expired":
            await self.renew(gen)
            raise Stale()
        if verdict.kind == "redo":
            raise Stale()
        raise verdict.arg

    async def renew(self, seen: int):
        async with self.turn:
            if self.gen != seen:
                return
            target = await self.find()
            if self.moved is not None:
                target = replace(target, dc=self.moved)
            self.target = target
            self.gen += 1
