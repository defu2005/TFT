#!/usr/bin/env python3
"""Đo CLI Rust release và CLI Node trên cùng workload, cùng một luồng.

Wall time là cả tiến trình, gồm ghi JSON. kernel_sec là vòng lặp, in trên stderr.
Bộ nhớ là VmHWM của tiến trình trên Linux, tính bằng KiB. Không đổi mặc định của CLI.
"""

import argparse
import json
import os
import platform
import statistics
import subprocess
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
CRATE = ROOT / "rust" / "economy-sim"
NODE = ["node", str(CRATE / "tools" / "node-batch.mjs"), "batch"]


def parse_summary(stderr: str) -> dict:
    line = next(item for item in stderr.splitlines() if item.startswith("tft.economy-kernel.summary "))
    fields = {}
    for token in line.split()[1:]:
        key, value = token.split("=", 1)
        fields[key] = value
    return fields


def run_once(command: list[str]) -> dict:
    started = time.perf_counter()
    completed = subprocess.run(command, cwd=ROOT, capture_output=True, text=True)
    wall = time.perf_counter() - started
    if completed.returncode != 0:
        raise SystemExit(f"command failed ({completed.returncode}): {' '.join(command)}\n{completed.stderr}")
    summary = parse_summary(completed.stderr)
    arm_sims = int(summary["arm_sims"])
    rss = summary["max_rss_kb"]
    return {
        "wall_sec": wall,
        "kernel_sec": float(summary["kernel_sec"]),
        "arm_sims": arm_sims,
        "arm_sims_per_wall_sec": arm_sims / wall,
        "arm_sims_per_kernel_sec": arm_sims / float(summary["kernel_sec"]),
        "max_rss_kb": None if rss == "na" else int(rss),
        "rows_sha256": summary["rows_sha256"],
        "threads": int(summary["threads"]),
    }


def measure(command: list[str], repeats: int, warmup: dict) -> dict:
    runs = [run_once(command) for _ in range(repeats)]
    hashes = {warmup["rows_sha256"], *(run["rows_sha256"] for run in runs)}
    if len(hashes) != 1:
        raise SystemExit(f"rowsSha256 changed across runs: {hashes}")
    return {"warmup": warmup, "runs": runs}


def summarize(runs: list[dict]) -> dict:
    def column(name: str) -> list[float]:
        return [float(run[name]) for run in runs]

    out = {}
    for name in ("wall_sec", "kernel_sec", "arm_sims_per_wall_sec", "arm_sims_per_kernel_sec"):
        values = column(name)
        out[name] = {
            "runs": values,
            "mean": statistics.fmean(values),
            "min": min(values),
            "max": max(values),
        }
    rss = [run["max_rss_kb"] for run in runs]
    out["max_rss_kb"] = rss
    return out


def display_command(command: list[str]) -> list[str]:
    shown = []
    for part in command:
        path = Path(part)
        try:
            shown.append(str(path.resolve().relative_to(ROOT)))
        except (OSError, ValueError):
            if part.startswith("/tmp/"):
                shown.append("$TMP/" + Path(part).name)
            else:
                shown.append(part)
    return shown


def cpu_model() -> str:
    try:
        for line in Path("/proc/cpuinfo").read_text().splitlines():
            if line.startswith("model name"):
                return line.split(":", 1)[1].strip()
    except OSError:
        return ""
    return ""


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--from", dest="start", type=int, default=0)
    parser.add_argument("--to", type=int, required=True)
    parser.add_argument("--trials", type=int, required=True)
    parser.add_argument("--threads", type=int, default=1)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--label", required=True)
    parser.add_argument("--rust-bin", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.threads != 1:
        raise SystemExit("this comparison is single-threaded; pass --threads 1")

    shared = [
        "--seed", str(args.seed),
        "--from", str(args.start),
        "--to", str(args.to),
        "--trials", str(args.trials),
        "--threads", "1",
    ]
    out_dir = Path(tempfile.mkdtemp(prefix=f"economy-kernel-{args.label}-"))
    rust_out = out_dir / "rust.json"
    node_out = out_dir / "node.json"
    rust_cmd = [str(args.rust_bin), "batch", *shared, "--output", str(rust_out)]
    node_cmd = [*NODE, *shared, "--output", str(node_out)]

    rust_probe = run_once(rust_cmd)
    node_probe = run_once(node_cmd)
    if rust_probe["rows_sha256"] != node_probe["rows_sha256"]:
        raise SystemExit(
            "parity failed before timing: "
            f"rust {rust_probe['rows_sha256']} node {node_probe['rows_sha256']}"
        )
    check = subprocess.run(
        [str(args.rust_bin), "check", "--input", str(node_out)],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    if check.returncode != 0:
        raise SystemExit(f"economy-sim check failed:\n{check.stderr}\n{check.stdout}")

    rust = measure(rust_cmd, args.repeats, rust_probe)
    node = measure(node_cmd, args.repeats, node_probe)
    if rust["runs"][0]["rows_sha256"] != node["runs"][0]["rows_sha256"]:
        raise SystemExit("parity failed during timing runs")

    report = {
        "label": args.label,
        "seed": args.seed,
        "from": args.start,
        "to": args.to,
        "trials": args.trials,
        "threads": 1,
        "scenarios": args.to - args.start,
        "arm_sims": (args.to - args.start) * args.trials * 3,
        "repeats_after_warmup": args.repeats,
        "rows_sha256": rust["runs"][0]["rows_sha256"],
        "check": check.stdout.strip(),
        "machine": {
            "platform": platform.platform(),
            "machine": platform.machine(),
            "cpu": cpu_model(),
            "cpus": os.cpu_count(),
            "python": platform.python_version(),
            "node": subprocess.check_output(["node", "--version"], text=True).strip(),
            "rustc": subprocess.check_output(["rustc", "--version"], text=True).strip(),
        },
        "commands": {"rust": display_command(rust_cmd), "node": display_command(node_cmd)},
        "rust": {"warmup_not_scored": rust["warmup"], "measured": summarize(rust["runs"])},
        "node": {"warmup_not_scored": node["warmup"], "measured": summarize(node["runs"])},
        "limits": [
            "Một luồng mỗi bên. CLI từ chối --threads khác 1.",
            "wall_sec gồm khởi động tiến trình và ghi JSON hợp đồng.",
            "kernel_sec chỉ bọc vòng lặp runScenario, không gồm JSON.",
            "max_rss_kb là VmHWM đọc trong tiến trình trên Linux sau khi ghi JSON.",
            "Ba lượt tính điểm chạy sau một lượt warmup. Không bỏ lượt nào.",
            "Dữ liệu synthetic, không phải ván TFT thật.",
        ],
    }
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
    print(json.dumps({
        "label": args.label,
        "rows_sha256": report["rows_sha256"],
        "arm_sims": report["arm_sims"],
        "rust_wall_mean": report["rust"]["measured"]["wall_sec"]["mean"],
        "node_wall_mean": report["node"]["measured"]["wall_sec"]["mean"],
        "rust_per_wall": report["rust"]["measured"]["arm_sims_per_wall_sec"]["mean"],
        "node_per_wall": report["node"]["measured"]["arm_sims_per_wall_sec"]["mean"],
        "rust_rss": report["rust"]["measured"]["max_rss_kb"],
        "node_rss": report["node"]["measured"]["max_rss_kb"],
    }, indent=2))


if __name__ == "__main__":
    main()
