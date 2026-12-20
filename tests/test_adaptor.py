# SPDX-License-Identifier: MIT OR Apache-2.0

import asyncio
import os
import stat

import pytest
from helpers import BLOCK, fetch_url, sample
from test_judge_fetch import rpc

import tgadoptor.adaptor as adaptor_mod
import tgadoptor.locate as locate_mod
from tgadoptor import Adaptor
from tgadoptor.locate import Found, Target

DATA = sample()
SIZE = len(DATA)


class Client:
    def __init__(self):
        self.asked = []

    async def get_messages(self, chat, msg_id):
        self.asked.append((chat, msg_id))
        return object()


class Wire:
    def __init__(self, script=(), expired=None):
        self.script, self.seen, self.expired = list(script), [], expired

    async def get(self, dc, location, offset, limit):
        self.seen.append((dc, location, offset))
        if location == self.expired:
            raise rpc("FILE_REFERENCE_EXPIRED")
        if self.script:
            step = self.script.pop(0)
            if isinstance(step, Exception):
                raise step
        return DATA[offset : offset + limit]


@pytest.fixture(autouse=True)
def found(monkeypatch):
    calls = []

    def fake(message):
        calls.append(1)
        return Found(Target(f"loc{len(calls)}", 2), "clip.mp4", "video/mp4", SIZE, "tg-1")

    monkeypatch.setattr(adaptor_mod, "found_in", fake)
    monkeypatch.setattr(locate_mod, "found_in", fake)
    return calls


def test_serve_gives_exact_ranges():
    async def go():
        ad = Adaptor(Client(), wire=Wire())
        url = await ad.serve("@bot", 7)
        assert url.endswith("/clip.mp4")
        status, head, body = await fetch_url(url, f"bytes={BLOCK - 5}-{BLOCK + 5}")
        assert status == 206 and body == DATA[BLOCK - 5 : BLOCK + 6]
        assert head["etag"] == '"tg-1"'
        assert ad.unserve(url)
        await ad.aclose()

    asyncio.run(go())


def test_expired_reference_is_looked_up_once_and_reads_continue(found):
    async def go():
        client = Client()
        wire = Wire(expired="loc1")
        ad = Adaptor(client, wire=wire, slots=4)
        url = await ad.serve(-100123, 9)
        status, _, body = await fetch_url(url)
        assert status == 200 and body == DATA
        assert client.asked == [(-100123, 9)] * 2
        assert len(found) == 2
        assert wire.seen[-1][1] == "loc2"
        await ad.aclose()

    asyncio.run(go())


def test_moved_file_switches_dc_for_later_reads():
    async def go():
        wire = Wire([rpc("FILE_MIGRATE_X", 4, 303)])
        ad = Adaptor(Client(), wire=wire)
        url = await ad.serve("@bot", 1)
        status, _, body = await fetch_url(url)
        assert status == 200 and body == DATA
        assert wire.seen[0][0] == 2 and {dc for dc, _, _ in wire.seen[1:]} == {4}
        await ad.aclose()

    asyncio.run(go())


def test_a_message_object_skips_the_lookup(found):
    async def go():
        class Chat:
            id = -1001

        class Message:
            chat, id = Chat(), 55

        client = Client()
        ad = Adaptor(client, wire=Wire())
        file = await ad.open(Message())
        assert file.name == "clip.mp4" and client.asked == []
        await ad.aclose()

    asyncio.run(go())


def test_download_hands_the_served_url_to_the_fork(tmp_path):
    fork = tmp_path / "fork.py"
    fork.write_text(
        "#!/usr/bin/env python3\n"
        "import os, sys, urllib.request\n"
        "a = sys.argv[1:]\n"
        "d, n = a[a.index('--save-dir') + 1], a[a.index('--save-name') + 1]\n"
        "open(os.path.join(d, n), 'wb').write(urllib.request.urlopen(a[0]).read())\n"
    )
    fork.chmod(fork.stat().st_mode | stat.S_IEXEC)

    async def go():
        ad = Adaptor(Client(), wire=Wire(), fork=str(fork))
        out = await ad.download("@bot", 3, tmp_path / "dl")
        assert out == tmp_path / "dl" / "clip.mp4" and out.read_bytes() == DATA
        assert ad.bridge.port() > 0
        await ad.aclose()

    asyncio.run(go())


def test_fork_comes_from_the_environment(monkeypatch):
    monkeypatch.setenv("TGADOPTOR_FORK", "/opt/fork")
    assert Adaptor(Client(), wire=Wire()).fork == "/opt/fork"
