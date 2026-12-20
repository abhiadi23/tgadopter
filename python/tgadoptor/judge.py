# SPDX-License-Identifier: MIT OR Apache-2.0

import asyncio
from typing import NamedTuple, Optional

from .faults import Fatal, Fault, Net, Throttle

WAITS = ("FLOOD_WAIT", "FLOOD_PREMIUM_WAIT", "SLOWMODE_WAIT")


class Verdict(NamedTuple):
    kind: str
    arg: Optional[object] = None


def judge(exc: BaseException) -> Verdict:
    """moved(dc), expired, redo, or fail(fault)."""
    if isinstance(exc, Fault):
        return Verdict("fail", exc)
    rid = str(getattr(exc, "ID", None) or "")
    value = getattr(exc, "value", None)
    code = getattr(exc, "CODE", None)
    if rid.startswith("FILE_MIGRATE") and isinstance(value, int):
        return Verdict("moved", value)
    if rid.startswith("FILE_REFERENCE"):
        return Verdict("expired")
    if rid.startswith(WAITS):
        seconds = value if isinstance(value, (int, float)) else 1
        return Verdict("fail", Throttle(seconds))
    if rid == "CONNECTION_NOT_INITED":
        return Verdict("redo")
    text = f"{rid or type(exc).__name__}: {exc}"
    if isinstance(code, int) and code >= 500:
        return Verdict("fail", Net(text))
    if isinstance(exc, (OSError, EOFError, asyncio.TimeoutError)):
        return Verdict("fail", Net(text))
    return Verdict("fail", Fatal(text))


def fault(exc: BaseException) -> Fault:
    """For calls with no state to repair, such as looking up a message."""
    verdict = judge(exc)
    if verdict.kind == "fail":
        return verdict.arg
    return Net(f"{verdict.kind}: {exc}")
