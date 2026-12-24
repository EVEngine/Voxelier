#!/usr/bin/env bash
set -euo pipefail
: "${EVE_BIN:?Set EVE_BIN to the eve executable}"
: "${JOVOX_PLUGIN:?Set JOVOX_PLUGIN to the absolute path of the native plugin}"
: "${JOVOX_WEIGHTS:?Set JOVOX_WEIGHTS to the JoVox Robust safetensors file}"
: "${DINOV3_DIR:?Set DINOV3_DIR to the local DINOv3 model directory}"
dir=$(cd "$(dirname "$0")" && pwd)
mkdir -p "${1:?Supply an output directory}/raw"
out=$(cd "$1" && pwd)
for part in hull bench oar-A oar-B oarlock-A oarlock-B; do
 export JOVOX_IMAGE="$dir/references/$part.png"
 export JOVOX_OUTPUT="$out/raw/$part.vox"
 if [[ ! -f "$JOVOX_OUTPUT" ]]; then
   "$EVE_BIN" run --no-window -r "$dir/../parts.nut" "$out/raw"
 fi
done
node "$dir/assemble.mjs" "$out/raw" "$dir/references" "$out"
