# SPDX-License-Identifier: MIT OR Apache-2.0

import asyncio
import http.client
from urllib.parse import urlparse

BLOCK = 1 << 20


def sample(size: int = 5 * BLOCK + 1234) -> bytes:
    return bytes((i * 7 + i // 251) % 256 for i in range(size))


class Reads:
    """A fetch that serves `data` and checks the contract the server promises."""

    def __init__(self, data: bytes, before=None):
        self.data = data
        self.calls = []
        self.before = before

    async def __call__(self, offset: int, limit: int) -> bytes:
        assert offset % 4096 == 0 and limit % 4096 == 0, (offset, limit)
        assert limit <= BLOCK and offset // BLOCK == (offset + limit - 1) // BLOCK
        self.calls.append((offset, limit))
        if self.before:
            await self.before(offset, limit, len(self.calls))
        return self.data[offset : offset + limit]


def get(url: str, rng: str = ""):
    u = urlparse(url)
    conn = http.client.HTTPConnection(u.hostname, u.port, timeout=20)
    conn.request("GET", u.path, headers={"Range": rng} if rng else {})
    res = conn.getresponse()
    try:
        body = res.read()
    finally:
        conn.close()
    return res.status, {k.lower(): v for k, v in res.getheaders()}, body


async def fetch_url(url: str, rng: str = ""):
    return await asyncio.get_running_loop().run_in_executor(None, get, url, rng)
