# SPDX-License-Identifier: MIT OR Apache-2.0

import argparse
import asyncio
import os
import re
import sys

from .adaptor import Adaptor


def chat_of(text: str):
    return int(text) if re.fullmatch(r"-?\d+", text) else text


def parser() -> argparse.ArgumentParser:
    top = argparse.ArgumentParser(prog="tgadoptor")
    sub = top.add_subparsers(dest="cmd", required=True)
    for name in ("serve", "get"):
        p = sub.add_parser(name)
        p.add_argument("chat")
        p.add_argument("msg_id", type=int)
        p.add_argument("--slots", type=int, default=8)
        p.add_argument("--pool", type=int, default=4)
    get = sub.choices["get"]
    get.add_argument("out_dir", nargs="?", default="downloads")
    get.add_argument("--fork")
    get.add_argument("--threads", type=int, default=16)
    get.add_argument("--conns", type=int, default=8)
    get.add_argument("--block-mib", type=int, default=4)
    get.add_argument("--prefetch", type=int, default=2)
    return top


def client():
    try:
        from cbgram import Client
    except ImportError:
        from pyrogram import Client
    return Client(
        os.environ.get("SESSION", "tgadoptor"),
        api_id=int(os.environ["API_ID"]),
        api_hash=os.environ["API_HASH"],
        bot_token=os.environ.get("BOT_TOKEN"),
    )


async def run(args):
    async with client() as app:
        ad = Adaptor(app, slots=args.slots, pool=args.pool, fork=getattr(args, "fork", None))
        try:
            chat = chat_of(args.chat)
            if args.cmd == "serve":
                print(await ad.serve(chat, args.msg_id), flush=True)
                await asyncio.Event().wait()
            else:
                out = await ad.download(
                    chat,
                    args.msg_id,
                    args.out_dir,
                    threads=args.threads,
                    conns=args.conns,
                    block_mib=args.block_mib,
                    prefetch=args.prefetch,
                )
                print(out)
        finally:
            await ad.aclose()


def main():
    args = parser().parse_args()
    for key in ("API_ID", "API_HASH"):
        if key not in os.environ:
            sys.exit(f"set {key} in the environment")
    try:
        asyncio.run(run(args))
    except KeyboardInterrupt:
        pass
