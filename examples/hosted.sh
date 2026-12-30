#!/usr/bin/env bash
# Paid. Run every case three times per model, with the cancellation guard off and on.
# Needs OPENROUTER_API_KEY. Finished runs are kept; an interrupted run starts again.
set -euo pipefail
out=${1:-local-runs/hosted}
mkdir -p "$out"
export OPENAI_BASE_URL=https://openrouter.ai/api/v1 OPENAI_API_KEY=${OPENROUTER_API_KEY:?}
unset MCPBENCH_INPUT_USD_PER_MILLION MCPBENCH_OUTPUT_USD_PER_MILLION
uv sync --frozen
run_model() {
    local model=$1 name=${1##*/} guard repetition file
    for repetition in 1 2 3; do
        for guard in off on; do
            file="$out/$name-guard-$guard-$repetition.json"
            [[ -e $file ]] && continue
            .venv/bin/mcpbench all --model "$model" $([[ $guard == on ]] && echo --guard) --json >"$file.tmp"
            mv "$file.tmp" "$file"
        done
    done
}
pids=()
for model in meta-llama/llama-3.3-70b-instruct openai/gpt-4.1-nano mistralai/mistral-small-3.2-24b-instruct; do
    run_model "$model" &
    pids+=($!)
done
status=0
for pid in "${pids[@]}"; do wait "$pid" || status=1; done
exit $status
