# SPDX-License-Identifier: MIT OR Apache-2.0

import asyncio
import pytest

from tgadoptor.faults import Fatal, Net, Stale, Throttle
from tgadoptor.fetch import TgFetch
from tgadoptor.judge import fault, judge
from tgadoptor.locate import Target


def rpc(rid, value=None, code=400):
    cls = type(rid, (Exception,), {"ID": rid, "CODE": code})
    err = cls(rid)
    err.value = value
    return err


def test_flood_keeps_the_wait():
    v = judge(rpc("FLOOD_WAIT_X", 7, 420))
    assert v.kind == "fail" and isinstance(v.arg, Throttle) and v.arg.seconds == 7.0
    assert judge(rpc("FLOOD_PREMIUM_WAIT_X", 3, 420)).arg.seconds == 3.0


def test_migrate_names_the_dc():
    assert judge(rpc("FILE_MIGRATE_X", 4, 303)) == ("moved", 4)


def test_expired_reference():
    assert judge(rpc("FILE_REFERENCE_EXPIRED")).kind == "expired"
    assert judge(rpc("FILE_REFERENCE_0")).kind == "expired"


def test_lost_connection_state_is_redone():
    assert judge(rpc("CONNECTION_NOT_INITED")).kind == "redo"


def test_auth_and_invalid_are_fatal():
    for rid, code in [("AUTH_KEY_UNREGISTERED", 401), ("LOCATION_INVALID", 400), ("OFFSET_INVALID", 400)]:
        v = judge(rpc(rid, None, code))
        assert v.kind == "fail" and isinstance(v.arg, Fatal)


def test_server_trouble_and_io_retry():
    assert isinstance(judge(rpc("INTERNAL", None, 500)).arg, Net)
    assert isinstance(judge(ConnectionResetError("x")).arg, Net)
    assert isinstance(judge(asyncio.TimeoutError()).arg, Net)
    assert isinstance(judge(ValueError("x")).arg, Fatal)


def test_a_fault_passes_through_and_lookup_failures_are_faults():
    f = Throttle(2)
    assert judge(f).arg is f
    assert isinstance(fault(rpc("FILE_MIGRATE_X", 2, 303)), Net)


class Wire:
    def __init__(self, script):
        self.script, self.seen = list(script), []

    async def get(self, dc, location, offset, limit):
        self.seen.append((dc, location, offset))
        step = self.script.pop(0) if self.script else b"ok"
        if isinstance(step, Exception):
            raise step
        return step


class Find:
    def __init__(self):
        self.calls = 0

    async def __call__(self):
        self.calls += 1
        await asyncio.sleep(0.01)
        return Target(f"loc{self.calls}", 2)


def run(coro):
    return asyncio.run(coro)


def test_moved_switches_dc_and_asks_for_a_retry():
    async def go():
        wire = Wire([rpc("FILE_MIGRATE_X", 4, 303)])
        fetch = TgFetch(wire, Find(), Target("loc0", 2))
        with pytest.raises(Stale):
            await fetch(0, 4096)
        assert await fetch(0, 4096) == b"ok"
        assert [s[0] for s in wire.seen] == [2, 4]

    run(go())


def test_expired_reference_is_renewed_once_for_all_callers():
    async def go():
        wire = Wire([rpc("FILE_REFERENCE_EXPIRED")] * 6)
        find = Find()
        fetch = TgFetch(wire, find, Target("loc0", 2))
        out = await asyncio.gather(*(fetch(i * 4096, 4096) for i in range(6)), return_exceptions=True)
        assert all(isinstance(e, Stale) for e in out)
        assert find.calls == 1
        assert await fetch(0, 4096) == b"ok"
        assert wire.seen[-1][1] == "loc1"

    run(go())


def test_renewed_target_keeps_the_new_dc():
    async def go():
        wire = Wire([rpc("FILE_MIGRATE_X", 5, 303), rpc("FILE_REFERENCE_EXPIRED")])
        fetch = TgFetch(wire, Find(), Target("loc0", 2))
        for _ in range(2):
            with pytest.raises(Stale):
                await fetch(0, 4096)
        await fetch(0, 4096)
        assert wire.seen[-1][0] == 5

    run(go())


def test_flood_and_fatal_pass_to_the_caller():
    async def go():
        wire = Wire([rpc("FLOOD_WAIT_X", 9, 420), rpc("LOCATION_INVALID")])
        fetch = TgFetch(wire, Find(), Target("loc0", 2))
        with pytest.raises(Throttle) as t:
            await fetch(0, 4096)
        assert t.value.seconds == 9.0
        with pytest.raises(Fatal):
            await fetch(0, 4096)

    run(go())
