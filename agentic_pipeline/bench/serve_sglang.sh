#!/usr/bin/env bash
# Baseline SGLang server: Qwen3-14B-AWQ plus the EAGLE3 head, fp16 KV, radix cache on, no offload.
# Run from env-sglang, after experiments/prepare_sglang_draft.sh. Needs RUN_ID, MAX_MODEL_LEN, MAX_NUM_SEQS, MAX_BATCHED_TOKENS,
# EVICTION_POLICY (lru lfu slru priority tlru agent) and PREEMPTION_POLICY (length, priority or continuum).
# tlru also needs TLRU_THRESHOLD and TLRU_NEXT_PROMPT, both in tokens.
# agent (cse291-agent-evict branch) also needs AGENT_IDLE_S and AGENT_SHARED_HITS.
# continuum (cse291-continuum branch) also needs CONTINUUM_TTL_S, the KV pin time in seconds, and takes an optional
# CONTINUUM_POLICY (default base). Optional MEM_FRACTION_STATIC (default 0.85) sizes the KV pool.
# Optional KV_CACHE_DTYPE (default auto = fp16; fp8_e4m3 matches Raghu's fp8 vLLM runs).
set -euo pipefail

source "$(dirname "${BASH_SOURCE[0]}")/serve_env.sh"

extra_args=()
if [[ "${EVICTION_POLICY}" == "tlru" ]]; then
  require_env TLRU_THRESHOLD TLRU_NEXT_PROMPT
  extra_args+=(--radix-eviction-policy-config
    "{\"threshold\": ${TLRU_THRESHOLD}, \"next_prompt_estimate\": ${TLRU_NEXT_PROMPT}}")
fi
if [[ "${EVICTION_POLICY}" == "agent" ]]; then
  require_env AGENT_IDLE_S AGENT_SHARED_HITS
  extra_args+=(--radix-eviction-policy-config
    "{\"idle_s\": ${AGENT_IDLE_S}, \"shared_hits\": ${AGENT_SHARED_HITS}}")
fi
if [[ "${PREEMPTION_POLICY}" == "priority" ]]; then
  extra_args+=(--enable-priority-scheduling)
fi
if [[ "${PREEMPTION_POLICY}" == "continuum" ]]; then
  require_env CONTINUUM_TTL_S
  # Which Continuum version (sglang/srt/managers/continuum_policies); base = the frozen fixed-TTL Continuum.
  CONTINUUM_POLICY="${CONTINUUM_POLICY:-base}"
  echo "CONTINUUM_POLICY=${CONTINUUM_POLICY}" >> "${RUN_DIR}/serve_config.env"
  extra_args+=(--schedule-policy continuum --continuum-ttl-s "${CONTINUUM_TTL_S}"
    --continuum-policy "${CONTINUUM_POLICY}")
  if [[ -n "${CONTINUUM_TTR_WEIGHTS:-}" ]]; then
    echo "CONTINUUM_TTR_WEIGHTS=${CONTINUUM_TTR_WEIGHTS}" >> "${RUN_DIR}/serve_config.env"
    extra_args+=(--continuum-ttr-weights "${CONTINUUM_TTR_WEIGHTS}")
  fi
  if [[ "${CONTINUUM_POLICY}" == "raghu-adaptive" || "${CONTINUUM_POLICY}" == "raghu-adaptive2" ]]; then
    # Host KV tier for move / quant_move; 12 GB matches Raghu's vLLM OffloadingConnector cpu_bytes_to_use.
    echo "HICACHE_SIZE_GB=12" >> "${RUN_DIR}/serve_config.env"
    extra_args+=(--enable-hierarchical-cache --hicache-size 12)
  fi
fi
# Lower it to shrink the KV pool and create memory pressure; 0.85 is the measured default.
MEM_FRACTION_STATIC="${MEM_FRACTION_STATIC:-0.85}"
echo "MEM_FRACTION_STATIC=${MEM_FRACTION_STATIC}" >> "${RUN_DIR}/serve_config.env"
KV_CACHE_DTYPE="${KV_CACHE_DTYPE:-auto}"
echo "KV_CACHE_DTYPE=${KV_CACHE_DTYPE}" >> "${RUN_DIR}/serve_config.env"

# NO_SPECULATOR=1 drops the EAGLE3 head to measure its memory cost.
spec_args=(--speculative-algorithm EAGLE3
  --speculative-draft-model-path /data/models/Qwen3-14B-Eagle3
  --speculative-draft-model-quantization unquant
  --speculative-num-steps 3
  --speculative-eagle-topk 1
  --speculative-num-draft-tokens 4)
if [[ -n "${NO_SPECULATOR:-}" ]]; then spec_args=(); fi

# Prefill graphs for 8192-token chunks do not fit next to the KV pool on 24 GB, so prefill runs eagerly.
# The EAGLE3 draft config declares a 2048 context; the target model supports the longer one.
export SGLANG_ALLOW_OVERWRITE_LONGER_CONTEXT_LEN=1

python -m sglang.launch_server \
  --host 0.0.0.0 --port 30000 \
  --model-path Qwen/Qwen3-14B-AWQ \
  --dtype half --quantization awq \
  --context-length "${MAX_MODEL_LEN}" \
  --max-running-requests "${MAX_NUM_SEQS}" \
  --chunked-prefill-size "${MAX_BATCHED_TOKENS}" \
  --mem-fraction-static "${MEM_FRACTION_STATIC}" \
  --kv-cache-dtype "${KV_CACHE_DTYPE}" \
  --radix-eviction-policy "${EVICTION_POLICY}" \
  --retraction-policy "${PREEMPTION_POLICY}" \
  --disable-prefill-cuda-graph \
  --enable-metrics \
  --export-metrics-to-file --export-metrics-to-file-dir "${RUN_DIR}/sglang-request-metrics" \
  "${spec_args[@]}" \
  "${extra_args[@]}" \
  2>&1 | tee -a "${SERVE_LOG}"
