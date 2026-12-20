# SPDX-License-Identifier: MIT OR Apache-2.0

import pytest

from tgadoptor.cli import chat_of, parser


def test_chat_ids_and_names():
    assert chat_of("-1001234") == -1001234
    assert chat_of("@example_bot") == "@example_bot"
    assert chat_of("example_chat") == "example_chat"


def test_get_takes_an_output_dir_and_knobs():
    a = parser().parse_args(["get", "example_chat", "186", "out", "--conns", "6", "--fork", "/x"])
    assert (a.cmd, a.msg_id, a.out_dir, a.conns, a.fork) == ("get", 186, "out", 6, "/x")


def test_serve_needs_a_message():
    with pytest.raises(SystemExit):
        parser().parse_args(["serve", "example_chat"])
