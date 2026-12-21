"""Compare Continuum versions against base: one row per run in a compare group, with % change vs the base run.

    python results/ash_runs/build_ledger.py
    python results/ash_runs/scoreboard.py --group synth8-c8
    python results/ash_runs/scoreboard.py --group synth8-c8 --base-run <run_id>

The group is meta/<run_id>.json "compare_group"; put runs on the same tasks, concurrency, synthetic tool time and
KV pool in one group. The base row is the latest run with continuum_policy=base unless --base-run names one.
Lower is better for time metrics, higher for hit rate and task counts; the "better" column counts wins vs base.
"""

import argparse
import csv
from pathlib import Path

HERE = Path(__file__).resolve().parent

# (ledger column, header, True when higher is better)
METRICS = (
    ("mean_task_s", "task s", False),
    ("e2e_s_p50", "e2e p50", False),
    ("e2e_s_p90", "e2e p90", False),
    ("prefix_cache_hit_rate", "prefix hit", True),
    ("continuum_unpins_pressure", "pressure unpins", False),
    ("tasks_completed", "completed", True),
    ("tasks_submitted", "submitted", True),
)
ID_COLUMNS = ("continuum_policy", "continuum_ttl_s", "synth_tool_time_s", "concurrency", "mem_fraction_static")


def number(value: str) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def pick_base(rows: list[dict[str, str]], base_run: str | None) -> dict[str, str]:
    if base_run is not None:
        matches = [r for r in rows if r["run_id"] == base_run]
        if not matches:
            raise SystemExit(f"--base-run {base_run} is not in this group")
        return matches[0]
    bases = [r for r in rows if r["continuum_policy"] == "base"]
    if not bases:
        raise SystemExit("no run with continuum_policy=base in this group; pass --base-run")
    return max(bases, key=lambda r: r["date_utc"])


def cell(value: str, base_value: str, is_base: bool) -> str:
    v, b = number(value), number(base_value)
    if v is None:
        return "-"
    text = f"{v:.4g}"
    if is_base or b is None or b == 0:
        return text
    return f"{text} ({(v - b) / b * 100:+.0f}%)"


def wins(row: dict[str, str], base: dict[str, str]) -> str:
    better = worse = 0
    for column, _, higher in METRICS:
        v, b = number(row[column]), number(base[column])
        if v is None or b is None or v == b:
            continue
        if (v > b) == higher:
            better += 1
        else:
            worse += 1
    return f"{better}/{better + worse}"


def render(rows: list[dict[str, str]], base: dict[str, str]) -> str:
    header = ["run", *ID_COLUMNS, *(h for _, h, _ in METRICS), "better"]
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    for row in sorted(rows, key=lambda r: (r is not base, r["date_utc"])):
        is_base = row is base
        run = ("**base** " if is_base else "") + row["run_id"].rsplit("-", 1)[-1]
        cells = [run, *(row[c] or "-" for c in ID_COLUMNS)]
        cells += [cell(row[c], base[c], is_base) for c, _, _ in METRICS]
        cells.append("-" if is_base else wins(row, base))
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--group", required=True, help="compare_group from meta/<run_id>.json")
    parser.add_argument("--base-run", help="run_id to compare against (default: latest continuum_policy=base)")
    parser.add_argument("--ledger", type=Path, default=HERE / "ledger.csv")
    args = parser.parse_args()
    with args.ledger.open(newline="") as handle:
        rows = [r for r in csv.DictReader(handle) if r["compare_group"] == args.group and r["status"] == "ok"]
    if not rows:
        raise SystemExit(f"no ok runs in compare_group {args.group!r}")
    print(render(rows, pick_base(rows, args.base_run)))


if __name__ == "__main__":
    main()
