from typing import Any, Awaitable, Callable, Optional

__version__: str

class Bridge:
    def __init__(self, slots: int = 8, ahead: int = 2, tries: int = 6) -> None: ...
    def port(self) -> int: ...
    def add(
        self,
        fetch: Callable[[int, int], Awaitable[bytes]],
        lp: Any,
        name: str,
        mime: str,
        size: int,
        tag: Optional[str] = None,
    ) -> str: ...
    def remove(self, url: str) -> bool: ...
    def download(
        self,
        fetch: Callable[[int, int], Awaitable[bytes]],
        lp: Any,
        name: str,
        mime: str,
        size: int,
        tag: Optional[str],
        fork: str,
        out_dir: str,
        threads: int = 16,
        conns: int = 8,
        block_mib: int = 4,
        prefetch: int = 2,
    ) -> str: ...
    def close(self) -> None: ...
