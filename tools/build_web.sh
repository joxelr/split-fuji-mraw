#!/bin/sh
# Prepare the web page: build the package it loads (web/split_fuji_mraw.whl) and download Pyodide, the Python
# runtime it runs on, into web/pyodide/. The page loads everything from its own folder, so nothing is fetched
# from another site when it is used. Then serve the folder, for example with
#   python3 -m http.server -d web
set -e
cd "$(dirname "$0")/.."

staging=$(mktemp -d)
trap 'rm -rf "$staging"' EXIT
uv build --wheel --out-dir "$staging"
cp "$staging"/*.whl web/split_fuji_mraw.whl
echo "Built web/split_fuji_mraw.whl"

# Keep the version in step with the one in the checksums
pyodide_url=https://cdn.jsdelivr.net/pyodide/v314.0.8/full
mkdir -p web/pyodide
while read -r checksum file; do
    target="web/pyodide/$file"
    if ! echo "$checksum  $target" | shasum -a 256 -c - >/dev/null 2>&1; then
        echo "Downloading $file"
        curl -fsSL -o "$target" "$pyodide_url/$file"
        echo "$checksum  $target" | shasum -a 256 -c - >/dev/null || { echo "The checksum of $file is wrong." >&2; exit 1; }
    fi
done <<CHECKSUMS
1bb8cc14f9405aaa7cd4e00c12edd0a8539de9cc026618d6ee5a9663f367dc70 pyodide.mjs
22514b8be6980e28a02c8b1d6387ce8dfe666fc4edf8d547cff5dce29ff4d972 pyodide.asm.mjs
e14d49ceca9b4a0e274ea918f3a898de2d3880b6e5573a6cfe1a2267ecc70329 pyodide.asm.wasm
2bd3394a145bfbbe5bbc9d9d6ab9136abbb986c6fef6c142b3a2962227aa5c28 python_stdlib.zip
5dc2fc119108bc148c7457dc86e7675b5c87e1cafd420b9c34c1eaef7b36c010 pyodide-lock.json
CHECKSUMS
echo "Pyodide is in web/pyodide/"
