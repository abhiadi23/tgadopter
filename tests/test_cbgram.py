# SPDX-License-Identifier: MIT OR Apache-2.0

import asyncio
import contextlib
from types import SimpleNamespace

import pytest

pytest.importorskip("pyrogram")

from pyrogram import enums, errors, raw  # noqa: E402
from pyrogram.file_id import FileId, FileType  # noqa: E402

from tgadoptor.faults import Fatal, Net, Throttle  # noqa: E402
from tgadoptor.judge import judge  # noqa: E402
from tgadoptor.locate import describe, found_in  # noqa: E402
from tgadoptor.wire import CbWire  # noqa: E402


def test_real_errors_are_judged():
    v = judge(errors.FloodWait(value=9))
    assert isinstance(v.arg, Throttle) and v.arg.seconds == 9.0
    assert isinstance(judge(errors.FloodPremiumWait(value=4)).arg, Throttle)
    assert judge(errors.FileMigrate(value=4)) == ("moved", 4)
    assert judge(errors.FileMigrate303(value=5)) == ("moved", 5)
    assert judge(errors.FileReferenceExpired()).kind == "expired"
    assert isinstance(judge(errors.InternalServerError()).arg, Net)
    assert isinstance(judge(errors.AuthKeyUnregistered()).arg, Fatal)
    assert isinstance(judge(errors.LocationInvalid()).arg, Fatal)


def message(**doc):
    fid = FileId(
        file_type=FileType.DOCUMENT, dc_id=4, media_id=0xABCDEF, access_hash=99, file_reference=b"ref"
    ).encode()
    media = SimpleNamespace(file_id=fid, file_size=1234567, file_name="a.mp4", mime_type="video/mp4")
    for k, v in doc.items():
        setattr(media, k, v)
    return SimpleNamespace(id=5, media=enums.MessageMediaType.DOCUMENT, document=media, empty=False, service=None)


def test_a_real_file_id_becomes_a_location_and_meta():
    found = found_in(message())
    loc = found.target.location
    assert isinstance(loc, raw.types.InputDocumentFileLocation)
    assert (loc.id, loc.access_hash, loc.file_reference) == (0xABCDEF, 99, b"ref")
    assert found.target.dc == 4 and found.size == 1234567
    assert (found.name, found.mime, found.tag) == ("a.mp4", "video/mp4", "abcdef-1234567")


def test_missing_name_and_unusable_messages():
    assert found_in(message(file_name=None, mime_type=None)).name == "file_5"
    text = SimpleNamespace(id=1, media=None, empty=False, service=None)
    with pytest.raises(Fatal, match="text only"):
        found_in(text)
    assert describe(None).startswith("message is empty")
    with pytest.raises(Fatal, match="size is unknown"):
        found_in(message(file_size=0))


class Session:
    def __init__(self, tag, log):
        self.tag, self.log = tag, log

    async def invoke(self, query, timeout, sleep_threshold):
        assert isinstance(query, raw.functions.upload.GetFile)
        assert timeout > 0 and sleep_threshold == 0
        self.log.append((self.tag, query.offset, query.limit))
        return raw.types.upload.File(type=raw.types.storage.FileUnknown(), mtime=0, bytes=b"x" * 8)


class Client:
    def __init__(self):
        self.log, self.made, self.open = [], 0, 0

    @contextlib.asynccontextmanager
    async def _media_pool(self, dc, n):
        self.made += 1
        self.open += 1
        try:
            async def pool():
                await asyncio.sleep(0.01)
                return [Session(f"{dc}.{i}", self.log) for i in range(n)]

            yield asyncio.ensure_future(pool())
        finally:
            self.open -= 1


def test_wire_builds_one_pool_per_dc_and_spreads_reads():
    async def go():
        client = Client()
        wire = CbWire(client, pool=3)
        loc = found_in(message()).target.location
        out = await asyncio.gather(*(wire.get(4, loc, i * 4096, 4096) for i in range(6)))
        assert out == [b"x" * 8] * 6
        assert client.made == 1
        assert sorted({t for t, _, _ in client.log}) == ["4.0", "4.1", "4.2"]
        await wire.get(5, loc, 0, 4096)
        assert client.made == 2
        await wire.aclose()
        assert client.open == 0

    asyncio.run(go())


def test_a_cdn_redirect_is_fatal():
    class Cdn(Session):
        async def invoke(self, query, timeout, sleep_threshold):
            return object()

    class C(Client):
        @contextlib.asynccontextmanager
        async def _media_pool(self, dc, n):
            async def pool():
                return [Cdn("c", self.log)]

            yield asyncio.ensure_future(pool())

    async def go():
        wire = CbWire(C(), pool=1)
        with pytest.raises(Fatal, match="CDN"):
            await wire.get(2, found_in(message()).target.location, 0, 4096)

    asyncio.run(go())
