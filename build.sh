#!/usr/bin/env sh
# Build the Rust core. Works on Linux, macOS and Termux.
set -e
cd "$(dirname "$0")"
PY=${PYTHON:-python3}

if [ -n "$TERMUX_VERSION" ] || [ -d /data/data/com.termux ]; then
  echo ">> Termux detected"
  pkg install -y rust clang python >/dev/null 2>&1 || true
  PYVER=$($PY -c 'import sys;print(f"{sys.version_info[0]}.{sys.version_info[1]}")')
  export RUSTFLAGS="$RUSTFLAGS -C link-arg=-L${PREFIX}/lib -C link-arg=-lpython${PYVER}"
  cargo build --release
  cp target/release/lib_core.so python/tgadoptor/_core.abi3.so
  DEST=$($PY -c 'import sysconfig;print(sysconfig.get_paths()["purelib"])')
  echo "$PWD/python" > "$DEST/tgadoptor.pth"
else
  $PY -m pip install --quiet maturin
  $PY -m maturin build --release -o dist
  $PY -m pip install --force-reinstall dist/tgadoptor-*.whl
fi
$PY -c "from tgadoptor import _core; print('tgadoptor core', _core.__version__)"
