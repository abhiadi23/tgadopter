# SPDX-License-Identifier: MIT OR Apache-2.0

import asyncio
import functools
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from . import _core
from .fetch import TgFetch
from .locate import ByMessage, found_in
from .wire import CbWire

FORK = "N_m3u8DL-RE"


@dataclass
class Opened:
    fetch: TgFetch
    name: str
    mime: str
    size: int
    tag: str


class Adaptor:
    """Serves Telegram files through rangeway and hands them to the N_m3u8DL-RE fork."""

    def __init__(
        self,
        client,
        slots: int = 8,
        ahead: int = 2,
        pool: int = 4,
        fork: Optional[str] = None,
        wire=None,
    ):
        self.client = client
        self.fork = fork or os.environ.get("TGADOPTOR_FORK") or FORK
        self.wire = wire or CbWire(client, pool)
        self.bridge = _core.Bridge(slots, ahead)

    async def open(self, chat, msg_id: Optional[int] = None) -> Opened:
        """A document by chat and message id, or by a message object alone."""
        if msg_id is None:
            message, chat, msg_id = chat, chat.chat.id, chat.id
            find = ByMessage(self.client, chat, msg_id)
        else:
            find = ByMessage(self.client, chat, msg_id)
            message = await find.message()
        found = found_in(message)
        fetch = TgFetch(self.wire, find, found.target)
        return Opened(fetch, found.name, found.mime, found.size, found.tag)

    async def serve(self, chat, msg_id: Optional[int] = None) -> str:
        """A local URL for the file. Any Range capable client can read it."""
        file = await self.open(chat, msg_id)
        loop = asyncio.get_running_loop()
        args = (file.fetch, loop, file.name, file.mime, file.size, file.tag)
        return self.bridge.add(*args)

    def unserve(self, url: str) -> bool:
        return self.bridge.remove(url)

    async def download(
        self,
        chat,
        msg_id: Optional[int] = None,
        out_dir="downloads",
        threads: int = 16,
        conns: int = 8,
        block_mib: int = 4,
        prefetch: int = 2,
    ) -> Path:
        """Run the fork against the file and return the finished path."""
        file = await self.open(chat, msg_id)
        loop = asyncio.get_running_loop()
        call = functools.partial(
            self.bridge.download,
            file.fetch,
            loop,
            file.name,
            file.mime,
            file.size,
            file.tag,
            self.fork,
            str(out_dir),
            threads,
            conns,
            block_mib,
            prefetch,
        )
        return Path(await loop.run_in_executor(None, call))

    async def aclose(self):
        self.bridge.close()
        close = getattr(self.wire, "aclose", None)
        if close:
            await close()
