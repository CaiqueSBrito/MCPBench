#!/usr/bin/env bash
# Run from the repository root. Download only the pinned public GGUF weights.
# MCPBENCH_GUARD=1 turns on the cancellation guard; use a separate output directory.
set -euo pipefail
cache=${MCPBENCH_CACHE:-${XDG_CACHE_HOME:-$HOME/.cache}/mcpbench}
out=${1:-local-runs}
port=${MCPBENCH_PORT:-18326}
mkdir -p "$cache" "$out"
command -v llama-server >/dev/null
uv sync --frozen
export OPENAI_BASE_URL="http://127.0.0.1:$port/v1" OPENAI_API_KEY=local
unset MCPBENCH_INPUT_USD_PER_MILLION MCPBENCH_OUTPUT_USD_PER_MILLION
pid=
stop_server() {
    if [[ -n $pid ]]; then
        kill "$pid" 2>/dev/null || true
        wait "$pid" || true
        pid=
    fi
}
trap stop_server EXIT
run() {
    local id=$1 file="$cache/$2.gguf" source=$3 sha=$4
    if [[ -e $out/$id.json ]]; then echo "Choose a new output directory: $id already exists" >&2; exit 1; fi
    if [[ ! -e $file ]]; then
        curl -fLsS --retry 2 "https://huggingface.co/$source" -o "$file.part"
        mv "$file.part" "$file"
    fi
    echo "$sha  $file" | sha256sum -c -
    llama-server -m "$file" --alias "$id" --host 127.0.0.1 --port "$port" \
        -t 4 -tb 4 -np 1 -c 4096 -ngl 0 --seed 42 --jinja --reasoning off \
        >"$out/$id.log" 2>&1 &
    pid=$!
    curl -fsS --retry 25 --retry-connrefused --retry-delay 1 --max-time 3 \
        "http://127.0.0.1:$port/health" -o /dev/null
    kill -0 "$pid"
    curl -fsS "$OPENAI_BASE_URL/models" | jq -e --arg id "$id" '.data[0].id == $id' >/dev/null
    .venv/bin/mcpbench all --model "$id" ${MCPBENCH_GUARD:+--guard} --trace "$out/$id.jsonl" --json >"$out/$id.tmp"
    mv "$out/$id.tmp" "$out/$id.json"
    stop_server
    jq '.model, .summary' "$out/$id.json"
}
run Qwen2.5-0.5B-Instruct q05 Qwen/Qwen2.5-0.5B-Instruct-GGUF/resolve/9217f5db79a29953eb74d5343926648285ec7e67/qwen2.5-0.5b-instruct-q4_k_m.gguf 74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db
run Qwen3-0.6B q06 unsloth/Qwen3-0.6B-GGUF/resolve/50968a4468ef4233ed78cd7c3de230dd1d61a56b/Qwen3-0.6B-Q4_K_M.gguf ac2d97712095a558e31573f62f466a3f9d93990898b0ec79d7c974c1780d524a
run Qwen2.5-1.5B-Instruct q15 Qwen/Qwen2.5-1.5B-Instruct-GGUF/resolve/91cad51170dc346986eccefdc2dd33a9da36ead9/qwen2.5-1.5b-instruct-q4_k_m.gguf 6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e
