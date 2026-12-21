# SWE-bench engine runs (Ash)

A record of every SWE-bench Verified run on the EC2 box that compares serving engines and schedulers
(vLLM, SGLang, SGLang + Continuum), including failed attempts, plus Raghu's runs used as references.

## Files

| Path | What it is |
|---|---|
| `ledger.csv` | One row per run: settings, status, speed, cache and Continuum counters. Built by `build_ledger.py`. |
| `per_instance.csv` | One row per (run, SWE-bench task): requests, tokens, mean request time, exit status. |
| `meta/<run_id>.json` | Hand-written label, build, policies, dataset, comparison group and notes for one run. |
| `runs/<run_id>/` | Small files copied from the box: `run_metrics.csv`, `cell_done.json`, `serve_config.env`, `sessions.csv`, `report/{derived.json,gap_stats.csv,requests.csv}`, and the first and last `server_metrics` samples. |
| `pull_run.sh` | Copies those files for one or more run ids from the box. |
| `build_ledger.py` | Rebuilds both CSVs from `runs/` and `meta/`. |

Raw per-second metrics, traces, trajectories and server logs stay on the box in `/data/cse291-results/<run_id>/`.
Every run also appends a row to the team's `/data/cse291-results/all_runs.csv`.

## Adding a run

```bash
BOX=ash@<box-ip> SSH_KEY=/path/to/ash.pem results/ash_runs/pull_run.sh <run_id>
# write results/ash_runs/meta/<run_id>.json (copy a neighbour and edit it)
python results/ash_runs/build_ledger.py
```

`compare_group` says which runs are like for like: runs in the same group used the same tasks, concurrency,
context length and KV dtype. `reference` runs differ in task set or settings and are context only.

## How the runs were made

Box scripts live in `/data/ash-continuum/` (`ash-serve-arm.sh <normal|continuum>`, `ash-serve-vllm.sh`,
`ash-swe-arm.sh`, `ash-swe-vllm.sh`). They call `agentic_pipeline/bench/serve_{sglang,vllm}.sh` and
`agentic_pipeline/experiments/run_swebench.sh` (with `ENGINE=sglang|vllm`) from the copy in
`/data/ash-continuum/CSE291_LLM_Agent_Sys`, so the team's checkout and envs are never modified.
