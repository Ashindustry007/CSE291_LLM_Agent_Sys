#!/usr/bin/env bash
# Copy the small, durable files of one or more runs from the EC2 box into results/ash_runs/runs/<run_id>/.
#
#   BOX=ash@<box-ip> SSH_KEY=/path/to/ash.pem results/ash_runs/pull_run.sh <run_id> [<run_id> ...]
#
# Raw per-second metrics and traces stay on the box under /data/cse291-results/<run_id>; only the first and last
# server_metrics samples come over (counters are cumulative, so last minus first covers the run).
# Then add meta/<run_id>.json by hand and run build_ledger.py.
set -euo pipefail

: "${BOX:?set BOX=user@host}"
: "${SSH_KEY:?set SSH_KEY=/path/to/key.pem}"
[[ $# -ge 1 ]] || { echo "usage: $0 <run_id> [<run_id> ...]" >&2; exit 2; }

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REMOTE_ROOT=/data/cse291-results
FILES=(run_metrics.csv cell_done.json serve_config.env sessions.csv report/derived.json report/gap_stats.csv report/requests.csv)

for run_id in "$@"; do
  out="${HERE}/runs/${run_id}"
  mkdir -p "${out}/report"
  for f in "${FILES[@]}"; do
    # A run that failed early has no report/; keep going and record what exists.
    scp -q -i "${SSH_KEY}" "${BOX}:${REMOTE_ROOT}/${run_id}/${f}" "${out}/${f}" 2>/dev/null || echo "  ${run_id}: no ${f}" >&2
  done
  ssh -i "${SSH_KEY}" "${BOX}" "f=${REMOTE_ROOT}/${run_id}/server_metrics.jsonl; [[ -f \$f ]] && { head -n 1 \$f; tail -n 1 \$f; }" \
    > "${out}/server_metrics_first_last.jsonl" || true
  [[ -s "${out}/server_metrics_first_last.jsonl" ]] || rm -f "${out}/server_metrics_first_last.jsonl"
  rmdir "${out}/report" 2>/dev/null || true
  echo "pulled ${run_id}"
done
