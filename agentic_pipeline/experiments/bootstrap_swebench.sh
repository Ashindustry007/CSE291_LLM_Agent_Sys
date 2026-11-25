#!/usr/bin/env bash
# One-time EC2 setup for the SWE-bench Verified agent smoke. Run after bootstrap_ec2.sh (it builds /data/envs/vllm).
# Safe to re-run. Run from the repo root on the box: bash experiments/bootstrap_swebench.sh
# Installs SWE-agent into /data/envs/sweagent, writes the 200-task slice and the smoke set, pulls the smoke images,
# and checks the first one resets to its base commit.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DATA=/data
VLLM_PY="${DATA}/envs/vllm/bin/python"
SWEAGENT_ENV="${DATA}/envs/sweagent"
# Same pins as bootstrap_swesmith.sh; keep them in sync so both pipelines run the same agent.
SWE_AGENT_COMMIT=3ea751c087f32b16e039a2233dd6eefecef325d5
LITELLM_VERSION=1.110.0
INSTANCES_DIR="${DATA}/swebench"
FILL_COUNT=6
SMOKE_COUNT=20
SEED=291
SMOKE_FILE="${INSTANCES_DIR}/instances_smoke${SMOKE_COUNT}.jsonl"

export PATH="${HOME}/.local/bin:${PATH}"
export HF_HOME="${DATA}/hf" HUGGINGFACE_HUB_CACHE="${DATA}/hf/hub" TMPDIR="${DATA}/tmp" UV_CACHE_DIR="${DATA}/uv-cache"

docker info > /dev/null
mkdir -p "${INSTANCES_DIR}"

[[ -d "${DATA}/SWE-agent/.git" ]] || git clone https://github.com/SWE-agent/SWE-agent.git "${DATA}/SWE-agent"
git -C "${DATA}/SWE-agent" fetch --quiet origin "${SWE_AGENT_COMMIT}"
git -C "${DATA}/SWE-agent" checkout --quiet "${SWE_AGENT_COMMIT}"
[[ -x "${SWEAGENT_ENV}/bin/python" ]] || uv venv --python 3.12 "${SWEAGENT_ENV}"
VIRTUAL_ENV="${SWEAGENT_ENV}" uv pip install -e "${DATA}/SWE-agent" "litellm==${LITELLM_VERSION}"
"${SWEAGENT_ENV}/bin/python" -c "import sweagent, swerex"

# swesmith/run.py and report.py run in the vllm env; report.py needs plotly.
VIRTUAL_ENV="${DATA}/envs/vllm" uv pip install plotly

"${VLLM_PY}" "${REPO_ROOT}/swebench/select_verified.py" \
  --fill-count "${FILL_COUNT}" --smoke-count "${SMOKE_COUNT}" --seed "${SEED}" --out-dir "${INSTANCES_DIR}"

# One "<image> <base_commit>" line per smoke instance.
mapfile -t PAIRS < <("${VLLM_PY}" -c '
import json, sys
for line in open(sys.argv[1]):
    row = json.loads(line)
    print(row["image_name"], row["base_commit"])
' "${SMOKE_FILE}")

for pair in "${PAIRS[@]}"; do
  docker pull --platform linux/amd64 "${pair%% *}"
done

# Same sequence SWE-agent runs on reset (git fetch, git checkout <base_commit>); fail unless HEAD lands on that SHA.
image="${PAIRS[0]%% *}"
commit="${PAIRS[0]##* }"
head="$(docker run --rm --platform linux/amd64 --entrypoint bash "${image}" -c \
  "cd /testbed && git fetch && git checkout -q ${commit} && git rev-parse HEAD && /opt/miniconda3/envs/testbed/bin/python --version >&2" | tail -n 1)"
if [[ "${head}" != "${commit}" ]]; then
  echo "${image}: HEAD is ${head}, expected ${commit}" >&2
  exit 1
fi

echo "swebench bootstrap done: ${#PAIRS[@]} images, ${image} reset to ${commit}"
