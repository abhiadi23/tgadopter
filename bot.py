"""Speed test bot: reply to a file with /fast (tgadoptor) or /normal (plain cbgram)."""
import os
import shutil
import time

from cbgram import Client, filters
from tgadoptor import Adaptor

app = Client(
    "speedbot",
    api_id=int(os.environ["API_ID"]),
    api_hash=os.environ["API_HASH"],
    bot_token=os.environ["BOT_TOKEN"],
)
ad = None
OUT = "downloads"


def target(message):
    return message.reply_to_message


def report(label, path, secs):
    mb = os.path.getsize(path) / 1_048_576
    return f"{label}: {mb:.1f} MB in {secs:.1f}s = {mb / secs:.2f} MB/s"


@app.on_message(filters.command("fast"))
async def fast(client, message):
    global ad
    src = target(message)
    if not src:
        return await message.reply("Reply to a file with /fast")
    if ad is None:
        ad = Adaptor(client, slots=int(os.environ.get("SLOTS", 8)),
                     pool=int(os.environ.get("POOL", 4)))
    status = await message.reply("tgadoptor downloading...")
    t = time.monotonic()
    try:
        path = await ad.download(src, out_dir=OUT, conns=int(os.environ.get("CONNS", 8)))
    except Exception as e:
        return await status.edit(f"failed: {e!r}")
    await status.edit(report("tgadoptor", path, time.monotonic() - t))
    os.remove(path)


@app.on_message(filters.command("normal"))
async def normal(client, message):
    src = target(message)
    if not src:
        return await message.reply("Reply to a file with /normal")
    status = await message.reply("plain cbgram downloading...")
    t = time.monotonic()
    try:
        path = await src.download(file_name=f"{OUT}/normal_{src.id}")
    except Exception as e:
        return await status.edit(f"failed: {e!r}")
    await status.edit(report("plain cbgram", path, time.monotonic() - t))
    os.remove(path)


os.makedirs(OUT, exist_ok=True)
app.run()
