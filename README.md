# tgadoptor

Download Telegram files with [cbgram](https://github.com/abhiadi23/cbgram).
[rangeway](https://crates.io/crates/rangeway) serves the file as a local HTTP URL with exact Range support, and the
[N_m3u8DL-RE fork](https://github.com/abhiadi23/N-m3u8dl-multi) downloads that URL with many parallel ranges.

```
Telegram  <-  cbgram media sessions  <-  tgadoptor (Python)  <-  rangeway (Rust, PyO3)  <-  N_m3u8DL-RE fork
                 upload.getFile           repairs DC and          HTTP server, slot gate,       parallel ranges
                                          file reference          retry, flood stalls
```

cbgram is Python and cbcrypto is a Python extension only, so this is a Python package with a small Rust core. The core
wraps rangeway and calls back into Python for every aligned read. Reads go through cbgram's own media session pool.

## Install

```sh
pip install git+https://github.com/abhiadi23/cbgram
./build.sh
```

`build.sh` builds the Rust core. On Termux it runs `cargo build` and adds `python/` to the interpreter's path, anywhere
else it builds and installs a wheel with maturin. It needs Rust 1.85 or newer.

The fork must be on `PATH` as `N_m3u8DL-RE`, or set `TGADOPTOR_FORK` or pass `--fork`.

## Use

```sh
export API_ID=... API_HASH=...            # BOT_TOKEN for a bot, SESSION for the session name
python -m tgadoptor get @channel 186 downloads
python -m tgadoptor serve @channel 186    # prints the URL, any Range client can read it
```

From Python:

```python
from cbgram import Client
from tgadoptor import Adaptor

async with Client("me", api_id=..., api_hash=...) as app:
    ad = Adaptor(app, slots=8)
    path = await ad.download("@channel", 186, "downloads")
    url = await ad.serve(message)             # a message object works too
    await ad.aclose()
```

`slots` caps the `getFile` reads in flight across every file. `pool` is the number of connections per DC.
`threads`, `conns`, `block_mib` and `prefetch` go to the fork. Keep `conns` at or below `slots`.

## What it handles

- A moved file (`FILE_MIGRATE`) switches DC and retries.
- An expired file reference is looked up again once for all readers.
- `FLOOD_WAIT` stalls every read for the wait. A wait over 60 s fails the read.
- Network errors back off and retry. Auth and invalid location errors fail at once.
- A client that disconnects cancels its pending reads.

Not supported: CDN files, uploads, multi-range requests, anything but `GET` and `HEAD`.

## Layout

```
src/                 Rust core (PyO3): Bridge, the Python read callback, fault mapping
python/tgadoptor/    adaptor, wire (cbgram), fetch (repair), judge (errors), locate, cli
tests/               pytest, runs the real Rust server against fake reads
```

## Tests

```sh
./build.sh && python -m pytest
```

The suite serves fake files through the real Rust server and checks ranges, retries, throttling, cancellation and a
full download with a stand-in fork. The cbgram tests use cbgram's real error classes and TL types.
It has not been run against Telegram or on aarch64.

## License

MIT OR Apache-2.0
