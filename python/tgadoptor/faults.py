# SPDX-License-Identifier: MIT OR Apache-2.0

class Fault(Exception):
    """What the Rust side reads from a failed read: `kind`, and for a throttle `seconds`."""

    kind = "fatal"
    seconds = 0.0


class Throttle(Fault):
    kind = "throttle"

    def __init__(self, seconds):
        super().__init__(f"throttled for {seconds}s")
        self.seconds = float(seconds)


class Stale(Fault):
    kind = "stale"


class Net(Fault):
    kind = "net"


class Fatal(Fault):
    kind = "fatal"
