# SPDX-License-Identifier: MIT OR Apache-2.0

import asyncio
import http.client
import os
import stat
import time

import pytest
from helpers import BLOCK, Reads, fetch_url, sample

from tgadoptor import _core
from tgadoptor.faults import Fatal, Net, Stale, Throttle

DATA = sample()
SIZE = len(DATA)


def serve(fetch, **kw):
    bridge = _core.Bridge(**kw)
    url = bridge.add(fetch, asyncio.get_running_loop(), "clip.mp4", "video/mp4", SIZE, "t1")
    return bridge, url


def test_full_body_and_headers():
    async def go():
        reads = Reads(DATA)
        bridge, url = serve(reads)
        status, head, body = await fetch_url(url)
        assert status == 200 and body == DATA
        assert head["content-length"] == str(SIZE)
        assert head["accept-ranges"] == "bytes" and head["content-type"] == "video/mp4"
        assert head["etag"] == '"t1"'
        bridge.close()

    asyncio.run(go())


def test_ranges_are_exact_and_reads_stay_aligned():
    async def go():
        reads = Reads(DATA)
        bridge, url = serve(reads)
        cases = {
            "bytes=0-0": (0, 0),
            "bytes=500-2000000": (500, 2000000),
            f"bytes={BLOCK - 10}-{2 * BLOCK + 10}": (BLOCK - 10, 2 * BLOCK + 10),
            f"bytes={SIZE - 5}-": (SIZE - 5, SIZE - 1),
            "bytes=-10": (SIZE - 10, SIZE - 1),
            f"bytes=100-{SIZE * 3}": (100, SIZE - 1),
        }
        for spec, (a, b) in cases.items():
            status, head, body = await fetch_url(url, spec)
            assert status == 206, spec
            assert head["content-range"] == f"bytes {a}-{b}/{SIZE}", spec
            assert body == DATA[a : b + 1], spec
        status, head, _ = await fetch_url(url, f"bytes={SIZE}-")
        assert status == 416 and head["content-range"] == f"bytes */{SIZE}"
        bridge.close()

    asyncio.run(go())


def test_parallel_ranges_reassemble_the_file():
    async def go():
        reads = Reads(DATA)
        bridge, url = serve(reads, slots=4)
        step = 700_001
        spans = [(a, min(a + step, SIZE) - 1) for a in range(0, SIZE, step)]
        got = await asyncio.gather(*(fetch_url(url, f"bytes={a}-{b}") for a, b in spans))
        assert b"".join(body for _, _, body in got) == DATA
        bridge.close()

    asyncio.run(go())


def test_slot_cap_limits_reads_in_flight():
    async def go():
        live = peak = 0

        async def before(offset, limit, n):
            nonlocal live, peak
            live += 1
            peak = max(peak, live)
            await asyncio.sleep(0.03)
            live -= 1

        bridge, url = serve(Reads(DATA, before), slots=2, ahead=4)
        parts = [(i * BLOCK, (i + 1) * BLOCK - 1) for i in range(5)]
        await asyncio.gather(*(fetch_url(url, f"bytes={a}-{b}") for a, b in parts))
        assert 1 <= peak <= 2
        bridge.close()

    asyncio.run(go())


def test_stale_and_net_faults_are_retried():
    async def go():
        seen = set()

        async def before(offset, limit, n):
            if offset not in seen:
                seen.add(offset)
                raise Stale() if offset % 2 == 0 else Net("blip")

        bridge, url = serve(Reads(DATA, before), tries=6)
        status, _, body = await fetch_url(url)
        assert status == 200 and body == DATA
        bridge.close()

    asyncio.run(go())


def test_throttle_waits_then_succeeds():
    async def go():
        done = []

        async def before(offset, limit, n):
            if not done:
                done.append(1)
                raise Throttle(0.3)

        bridge, url = serve(Reads(DATA, before))
        t0 = time.monotonic()
        status, _, body = await fetch_url(url, "bytes=0-99")
        assert status == 206 and body == DATA[:100]
        assert time.monotonic() - t0 >= 0.3
        bridge.close()

    asyncio.run(go())


@pytest.mark.parametrize("boom", [Fatal("gone"), RuntimeError("plain error")])
def test_fatal_ends_the_body_without_retry(boom):
    async def go():
        async def before(offset, limit, n):
            if offset >= BLOCK:
                raise boom

        reads = Reads(DATA, before)
        bridge, url = serve(reads)
        with pytest.raises(http.client.IncompleteRead):
            await fetch_url(url)
        assert sum(1 for off, _ in reads.calls if off >= BLOCK) <= 2 * 8
        bridge.close()

    asyncio.run(go())


def test_wrong_return_type_is_fatal():
    async def go():
        async def bad(offset, limit):
            return "text"

        bridge, url = serve(bad)
        with pytest.raises(http.client.IncompleteRead):
            await fetch_url(url)
        bridge.close()

    asyncio.run(go())


def test_remove_closes_the_link():
    async def go():
        bridge, url = serve(Reads(DATA))
        assert (await fetch_url(url, "bytes=0-0"))[0] == 206
        assert bridge.remove(url) and not bridge.remove(url)
        assert (await fetch_url(url, "bytes=0-0"))[0] == 404
        bridge.close()

    asyncio.run(go())


def test_closed_bridge_refuses_work():
    async def go():
        bridge, _ = serve(Reads(DATA))
        bridge.close()
        with pytest.raises(RuntimeError):
            bridge.port()

    asyncio.run(go())


FORK = """#!/usr/bin/env python3
import os, sys, urllib.request
a = sys.argv[1:]
url, out, name = a[0], a[a.index("--save-dir") + 1], a[a.index("--save-name") + 1]
open(os.path.join(out, name + ".env"), "w").write(
    ",".join(os.environ.get(k, "") for k in ("N_M3U8DL_RE_BLOCK_MIB", "N_M3U8DL_RE_MAX_CONNECTIONS", "N_M3U8DL_RE_PREFETCH")))
if os.environ.get("FAIL"):
    sys.exit(3)
open(os.path.join(out, name), "wb").write(urllib.request.urlopen(url).read())
"""


def fork(tmp_path):
    path = tmp_path / "fork.py"
    path.write_text(FORK)
    path.chmod(path.stat().st_mode | stat.S_IEXEC)
    return str(path)


def test_download_runs_the_fork_and_returns_the_file(tmp_path):
    async def go():
        loop = asyncio.get_running_loop()
        reads = Reads(DATA)
        bridge = _core.Bridge(slots=4)
        call = lambda: bridge.download(  # noqa: E731
            reads, loop, "clip.mp4", "video/mp4", SIZE, None, fork(tmp_path), str(tmp_path / "out"), 16, 6, 8, 3
        )
        out = await loop.run_in_executor(None, call)
        assert open(out, "rb").read() == DATA
        assert open(out + ".env").read() == "8,6,3"
        with pytest.raises(FileExistsError):
            await loop.run_in_executor(None, call)
        bridge.close()

    asyncio.run(go())


def test_download_reports_a_failed_fork(tmp_path, monkeypatch):
    async def go():
        monkeypatch.setenv("FAIL", "1")
        loop = asyncio.get_running_loop()
        bridge = _core.Bridge()
        call = lambda: bridge.download(  # noqa: E731
            Reads(DATA), loop, "clip.mp4", "video/mp4", SIZE, None, fork(tmp_path), str(tmp_path / "o")
        )
        with pytest.raises(OSError, match="exited"):
            await loop.run_in_executor(None, call)
        bridge.close()

    asyncio.run(go())


def test_a_dropped_client_cancels_the_pending_read():
    import socket
    from urllib.parse import urlparse

    async def go():
        state = {"started": 0, "cancelled": 0}

        async def slow(offset, limit):
            state["started"] += 1
            try:
                await asyncio.sleep(10)
            except asyncio.CancelledError:
                state["cancelled"] += 1
                raise
            return DATA[offset : offset + limit]

        bridge, url = serve(slow)
        u = urlparse(url)
        sock = socket.create_connection((u.hostname, u.port))
        sock.sendall(f"GET {u.path} HTTP/1.1\r\nHost: x\r\nRange: bytes=0-99\r\n\r\n".encode())
        for _ in range(40):
            await asyncio.sleep(0.05)
            if state["started"]:
                break
        sock.close()
        for _ in range(60):
            await asyncio.sleep(0.05)
            if state["cancelled"]:
                break
        assert state == {"started": 1, "cancelled": 1}
        bridge.close()

    asyncio.run(go())
