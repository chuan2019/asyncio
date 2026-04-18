from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path


WORKLOAD_CONFIGS = {
    "sleep": {
        "extra_args": ["--delay-seconds", "0.1"],
    },
    "local-http": {
        "extra_args": ["--delay-seconds", "0.05"],
    },
    "mixed-http": {
        "extra_args": ["--delay-seconds", "0.05", "--cpu-iterations", "5000"],
    },
    "cpu": {
        "extra_args": ["--operations", "300", "--cpu-iterations", "15000"],
    },
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run the full asyncio vs threading benchmark suite.")
    parser.add_argument("--profile", choices=["quick", "article", "stress"], default="article")
    parser.add_argument("--model", choices=["asyncio", "threading", "both"], default="both")
    parser.add_argument(
        "--workloads",
        nargs="+",
        choices=sorted(WORKLOAD_CONFIGS.keys()),
        default=["sleep", "local-http", "mixed-http", "cpu"],
    )
    parser.add_argument("--output-root", type=Path, default=Path("suite-results"))
    parser.add_argument("--formats", nargs="+", choices=["png", "svg"], default=["png", "svg"])
    return parser.parse_args()


def run_command(command: list[str], cwd: Path) -> None:
    subprocess.run(command, cwd=cwd, check=True)


def main() -> None:
    args = parse_args()
    root = Path(__file__).resolve().parent
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    suite_dir = args.output_root / f"{args.profile}-{timestamp}"
    results_dir = suite_dir / "results"
    plots_dir = suite_dir / "plots"
    results_dir.mkdir(parents=True, exist_ok=True)
    plots_dir.mkdir(parents=True, exist_ok=True)

    csv_paths: list[Path] = []
    json_paths: list[Path] = []

    for workload in args.workloads:
        csv_path = results_dir / f"{workload}.csv"
        json_path = results_dir / f"{workload}.json"
        command = [
            sys.executable,
            "benchmark.py",
            "--workload",
            workload,
            "--profile",
            args.profile,
            "--model",
            args.model,
            "--output-csv",
            str(csv_path),
            "--output-json",
            str(json_path),
            *WORKLOAD_CONFIGS[workload]["extra_args"],
        ]
        run_command(command, root)
        csv_paths.append(csv_path)
        json_paths.append(json_path)

    plot_command = [
        sys.executable,
        "plot_results.py",
        *[str(path) for path in csv_paths],
        "--output-dir",
        str(plots_dir),
        "--formats",
        *args.formats,
    ]
    run_command(plot_command, root)

    manifest = {
        "profile": args.profile,
        "model": args.model,
        "workloads": args.workloads,
        "results_dir": str(results_dir),
        "plots_dir": str(plots_dir),
        "csv_files": [str(path) for path in csv_paths],
        "json_files": [str(path) for path in json_paths],
        "formats": args.formats,
    }
    (suite_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(suite_dir)


if __name__ == "__main__":
    main()