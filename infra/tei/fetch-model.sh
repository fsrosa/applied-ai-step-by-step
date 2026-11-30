#!/bin/sh
# Pre-fetch the reranker into the Hugging Face cache layout that TEI reads (/data = infra/data/tei-models).
# TEI's own downloader buffers Xet-backed files in RAM and gets OOM-killed even at 4 GB on a ~1.1 GB
# ONNX file (measured 2026-11-30, TEI 1.10.0). curl streams to disk. Idempotent: no network once cached.
set -eu

MODEL="${TEI_RERANK_MODEL:?TEI_RERANK_MODEL is not set}"
CACHE="/data/models--$(echo "$MODEL" | sed 's#/#--#g')"
AUTH=""
[ -n "${HF_TOKEN:-}" ] && AUTH="Authorization: Bearer ${HF_TOKEN}"

if [ -f "$CACHE/refs/main" ] && [ -f "$CACHE/snapshots/$(cat "$CACHE/refs/main")/.complete" ]; then
  echo "tei-model-fetch: $MODEL already cached"
  exit 0
fi

SHA=$(curl -fsSL ${AUTH:+-H "$AUTH"} "https://huggingface.co/api/models/$MODEL/revision/main" \
  | sed -n 's/.*"sha":"\([0-9a-f]\{40\}\)".*/\1/p' | head -n 1)
[ -n "$SHA" ] || { echo "tei-model-fetch: could not resolve revision of $MODEL" >&2; exit 1; }
SNAP="$CACHE/snapshots/$SHA"
mkdir -p "$SNAP/onnx" "$CACHE/refs"

# $1 = file in the repo; $2 = "required" or "optional"
fetch() {
  [ -f "$SNAP/$1" ] && return 0
  url="https://huggingface.co/$MODEL/resolve/$SHA/$1"
  if curl -fsSL --retry 3 ${AUTH:+-H "$AUTH"} -o "$SNAP/$1.part" "$url"; then
    mv "$SNAP/$1.part" "$SNAP/$1"
    echo "tei-model-fetch: $1 ($(wc -c < "$SNAP/$1") bytes)"
  else
    rm -f "$SNAP/$1.part"
    [ "$2" = optional ] || { echo "tei-model-fetch: failed to download $1" >&2; exit 1; }
  fi
}

fetch config.json required
fetch tokenizer.json required
fetch tokenizer_config.json optional
fetch special_tokens_map.json optional
fetch onnx/model.onnx optional
[ -f "$SNAP/onnx/model.onnx" ] || fetch model.safetensors required

echo "$SHA" > "$CACHE/refs/main"
touch "$SNAP/.complete"
echo "tei-model-fetch: $MODEL@$SHA ready"
