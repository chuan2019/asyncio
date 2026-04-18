# Asyncio vs Threading Benchmark Harness

This folder contains a self-contained benchmark harness for comparing `asyncio` and `threading` on I/O-heavy Python workloads.

## Files

- `benchmark.py`: benchmark runner with synthetic sleep, local HTTP, external HTTP, mixed HTTP plus CPU, and CPU-only control workloads.
- `plot_results.py`: plotting utility that turns benchmark CSV files into workload-specific charts plus a combined dashboard.
- `run_suite.py`: batch runner for the core benchmark set with timestamped output folders.
- `requirements.txt`: minimal dependencies for the harness and plotting.

## Environment setup

Create the local environment with `uv`:

```bash
uv venv --clear .venv
uv pip install --python .venv/bin/python -r requirements.txt
```

Activate it:

```bash
source .venv/bin/activate
```

## Run profiles

The benchmark CLI supports three profiles:

- `quick`: fast smoke test for local validation
- `article`: balanced defaults for publishable measurements
- `stress`: heavier run aimed at high-concurrency behavior

Profile defaults are applied only when you do not pass `--concurrency`, `--operations`, `--repeats`, or `--warmups` explicitly.

## Example benchmark commands

Quick synthetic sleep check:

```bash
python benchmark.py --workload sleep --profile quick --model both --output-csv results/sleep-quick.csv --output-json results/sleep-quick.json
```

Article-grade local HTTP benchmark:

```bash
python benchmark.py --workload local-http --profile article --model both --delay-seconds 0.05 --output-csv results/local-http.csv --output-json results/local-http.json
```

Mixed workload benchmark:

```bash
python benchmark.py --workload mixed-http --profile article --model both --delay-seconds 0.05 --cpu-iterations 5000 --output-csv results/mixed-http.csv --output-json results/mixed-http.json
```

CPU control benchmark:

```bash
python benchmark.py --workload cpu --profile article --model both --cpu-iterations 15000 --output-csv results/cpu.csv --output-json results/cpu.json
```

External HTTP sanity check:

```bash
python benchmark.py --workload external-http --profile quick --model both --http-timeout-seconds 30 --http-retries 2 --http-backoff-seconds 1.0 --external-url https://httpbin.org/delay/0.1 --output-csv results/external-http.csv
```

Run the full article-oriented suite in one command:

```bash
python run_suite.py --profile article --model both
```

## Output format

CSV output contains one row per measured run.

Important fields:

- `runtime_seconds`
- `throughput_ops_per_second`
- `p50_ms`, `p95_ms`, `p99_ms`
- `peak_rss_mb`
- `cpu_percent`
- `voluntary_ctx_switches`, `involuntary_ctx_switches`

JSON output includes the raw runs plus a simple median summary grouped by workload, model, and concurrency.

## Plotting

Generate plots from one or more CSV files:

```bash
python plot_results.py results/sleep-quick.csv results/local-http.csv --output-dir plots --formats png svg
```

The plotting script creates:

- one image per workload with four panels
- a combined dashboard across workloads
- a `plot-summary.md` table file with median metrics per concurrency level

## Suite runner

The suite runner creates a timestamped folder under `suite-results/` with:

- `results/` for raw CSV and JSON files
- `plots/` for PNG and SVG charts
- `manifest.json` describing the run inputs

Example:

```bash
python run_suite.py --profile article --model both --formats png svg
```

## Notes

- The local HTTP benchmark starts its own loopback server automatically.
- The external HTTP workload is intentionally not suitable as the primary evidence for the benchmark measurements.
- For large runs, close background applications so memory and CPU measurements are less noisy.