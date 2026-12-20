# SPDX-License-Identifier: MIT OR Apache-2.0

from dataclasses import dataclass

from .faults import Fatal
from .judge import fault


@dataclass(frozen=True)
class Target:
    location: object
    dc: int


@dataclass(frozen=True)
class Found:
    target: Target
    name: str
    mime: str
    size: int
    tag: str


def describe(message) -> str:
    if message is None or getattr(message, "empty", False):
        return "message is empty or not visible to this account"
    if getattr(message, "service", None):
        return "message is a service message"
    if getattr(message, "media", None) is None:
        return "message has text only"
    return f"media is {message.media.value}"


def found_in(message) -> Found:
    from pyrogram.client import _file_location
    from pyrogram.file_id import FileId

    kind = getattr(message, "media", None)
    media = getattr(message, kind.value, None) if kind is not None else None
    file_id = getattr(media, "file_id", None)
    if not file_id:
        raise Fatal(f"no file, {describe(message)}")
    decoded = FileId.decode(file_id)
    size = int(getattr(media, "file_size", 0) or 0)
    if size <= 0:
        raise Fatal("the file size is unknown")
    name = getattr(media, "file_name", None) or f"file_{message.id}"
    mime = getattr(media, "mime_type", None) or "application/octet-stream"
    target = Target(_file_location(decoded), decoded.dc_id)
    return Found(target, name, mime, size, f"{decoded.media_id:x}-{size}")


class ByMessage:
    """Finds a file's current location, with a fresh file reference."""

    def __init__(self, client, chat, msg_id):
        self.client, self.chat, self.msg_id = client, chat, msg_id

    async def message(self):
        try:
            return await self.client.get_messages(self.chat, self.msg_id)
        except Exception as e:
            raise fault(e) from e

    async def __call__(self) -> Target:
        return found_in(await self.message()).target
