"""Rebuild ledger.csv and per_instance.csv from runs/<run_id>/ (pulled files) and meta/<run_id>.json (labels).

    python results/ash_runs/build_ledger.py

Rewrites both CSVs from scratch on every call, so adding or fixing a run never leaves a stale row.
Every run with a meta file is listed, failed attempts too (their metric cells stay empty).
"""

import csv
import json
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
RUNS = HERE / "runs"
META = HERE / "meta"

META_FIELDS = (
    "label", "owner", "compare_group", "engine", "build", "queue_policy", "retraction_policy",
    "kv_dtype", "dataset", "concurrency", "status", "notes",
)
METRIC_FIELDS = {
    "wall_s": "wall_s",
    "requests": "requests",
    "output_tokens_total": "output_tokens_total",
    "output_tok_per_s": "output_tok_per_s",
    "ttft_s_p50": "ttft_s_p50",
    "tpot_s_p50": "tpot_s_p50",
    "tpot_s_p90": "tpot_s_p90",
    "e2e_s_p50": "e2e_s_p50",
    "e2e_s_p90": "e2e_s_p90",
    "prefix_cache_hit_rate": "prefix_cache_hit_rate",
    "peak_kv_usage": "peak_kv_usage",
    "preemptions": "preemptions",
    "spec_mean_accept_len": "spec_mean_accept_len",
    "continuum_pins": "continuum_pins",
    "continuum_unpins_ttl": "continuum_unpins_ttl",
    "continuum_unpins_next_turn": "continuum_unpins_next_turn",
    "continuum_unpins_pressure": "continuum_unpins_pressure",
}
# Knobs read from runs/<run_id>/serve_config.env; empty when a run predates the knob.
CONFIG_FIELDS = {
    "continuum_policy": "CONTINUUM_POLICY",
    "continuum_ttl_s": "CONTINUUM_TTL_S",
    "synth_tool_time_s": "SYNTH_TOOL_TIME_S",
    "mem_fraction_static": "MEM_FRACTION_STATIC",
}
COUNTERS = {
    "program_matches": ("sglang:continuum_program_matches_total",),
}
LEDGER_FIELDS = (
    "run_id", "date_utc", *META_FIELDS, *CONFIG_FIELDS, "tasks", "tasks_completed", "tasks_submitted", "kv_pool_gb",
    "job_wall_s",
    *METRIC_FIELDS, *COUNTERS, "mean_task_s",
)
INSTANCE_FIELDS = (
    "run_id", "label", "instance_id", "exit_status", "api_calls", "task_s", "requests",
    "prompt_tokens", "completion_tokens", "e2e_sum_s", "e2e_mean_s",
)


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open(newline="") as handle:
        return list(csv.DictReader(handle))


def read_env(path: Path) -> dict[str, str]:
    if not path.exists():
        return {}
    pairs = (line.split("=", 1) for line in path.read_text().splitlines() if "=" in line)
    return {key.strip(): value.strip() for key, value in pairs}


def counter_delta(run_dir: Path, names: tuple[str, ...]) -> float | None:
    path = run_dir / "server_metrics_first_last.jsonl"
    if not path.exists():
        return None
    first, last = (json.loads(line)["series"] for line in path.read_text().splitlines()[:2])
    keys = [k for k in last if k.split("{")[0] in names]
    if not keys:
        return None
    return sum(last[k] - first.get(k, 0.0) for k in keys)


def ledger_row(run_id: str, meta: dict[str, object]) -> dict[str, object]:
    run_dir = RUNS / run_id
    metrics = (read_csv(run_dir / "run_metrics.csv") or [{}])[0]
    cell = json.loads((run_dir / "cell_done.json").read_text()) if (run_dir / "cell_done.json").exists() else {}
    sessions = read_csv(run_dir / "sessions.csv")
    task_s = [float(s["t_end"]) - float(s["t_start"]) for s in sessions if s.get("t_end") and s.get("t_start")]
    row: dict[str, object] = {"run_id": run_id, "date_utc": run_id.rsplit("-", 1)[-1]}
    row.update({f: meta.get(f, "") for f in META_FIELDS})
    env = read_env(run_dir / "serve_config.env")
    row.update({out: env.get(key, "") for out, key in CONFIG_FIELDS.items()})
    counts = cell.get("status_counts") or {}
    row["tasks"] = len(sessions) if sessions else ""
    row["tasks_completed"] = counts.get("completed", "") if counts else ""
    row["tasks_submitted"] = sum(s.get("submitted") == "True" for s in sessions) if sessions else ""
    row["kv_pool_gb"] = cell.get("kv_pool_gb") or ""
    row["job_wall_s"] = cell.get("wall_s", "")
    row.update({out: metrics.get(src, "") for out, src in METRIC_FIELDS.items()})
    for out, names in COUNTERS.items():
        value = counter_delta(run_dir, names)
        row[out] = "" if value is None else value
    row["mean_task_s"] = round(sum(task_s) / len(task_s), 1) if task_s else ""
    return row


def instance_rows(run_id: str, label: str) -> list[dict[str, object]]:
    run_dir = RUNS / run_id
    by_trial: dict[str, list[dict[str, str]]] = defaultdict(list)
    for request in read_csv(run_dir / "report" / "requests.csv"):
        by_trial[request["trial"]].append(request)
    rows = []
    for s in read_csv(run_dir / "sessions.csv"):
        reqs = by_trial.get(s["instance_id"], [])
        e2e = [float(r["e2e_s"]) for r in reqs if r["e2e_s"]]
        rows.append({
            "run_id": run_id,
            "label": label,
            "instance_id": s["instance_id"],
            "exit_status": s.get("exit_status", ""),
            "api_calls": s.get("api_calls", ""),
            "task_s": round(float(s["t_end"]) - float(s["t_start"]), 2),
            "requests": len(reqs),
            "prompt_tokens": sum(int(r["prompt_tokens"]) for r in reqs if r["prompt_tokens"]),
            "completion_tokens": sum(int(r["completion_tokens"]) for r in reqs if r["completion_tokens"]),
            "e2e_sum_s": round(sum(e2e), 2),
            "e2e_mean_s": round(sum(e2e) / len(e2e), 3) if e2e else "",
        })
    return rows


def write_csv(path: Path, fields: tuple[str, ...], rows: list[dict[str, object]]) -> None:
    with path.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(fields))
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    metas = {p.stem: json.loads(p.read_text()) for p in sorted(META.glob("*.json"))}
    ordered = sorted(metas, key=lambda run_id: run_id.rsplit("-", 1)[-1])
    ledger = [ledger_row(run_id, metas[run_id]) for run_id in ordered]
    instances = [row for run_id in ordered for row in instance_rows(run_id, str(metas[run_id].get("label", "")))]
    write_csv(HERE / "ledger.csv", LEDGER_FIELDS, ledger)
    write_csv(HERE / "per_instance.csv", INSTANCE_FIELDS, instances)
    print(f"ledger.csv: {len(ledger)} runs; per_instance.csv: {len(instances)} rows")


if __name__ == "__main__":
    main()
