from __future__ import annotations

import argparse
import asyncio
import csv
import hashlib
import json
import math
import multiprocessing as mp
import os
import resource
import socket
import statistics
import sys
import threading
import time
from contextlib import nullcontext
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import aiohttp
import psutil
import requests
from aiohttp import web
from requests import Response


LOCAL_HOST = "127.0.0.1"
DEFAULT_MODELS = ["asyncio", "threading"]
DEFAULT_WORKLOADS = ["sleep", "local-http", "external-http", "mixed-http", "cpu"]
RUN_PROFILES: dict[str, dict[str, Any]] = {
    "quick": {
        "concurrency": [10, 100],
        "operations": 200,
        "repeats": 1,
        "warmups": 0,
    },
    "article": {
        "concurrency": [10, 100, 500, 1000],
        "operations": 1000,
        "repeats": 5,
        "warmups": 1,
    },
    "stress": {
        "concurrency": [100, 500, 1000, 2000, 5000],
        "operations": 2000,
        "repeats": 3,
        "warmups": 1,
    },
}


def percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    if len(values) == 1:
        return values[0]
    sorted_values = sorted(values)
    position = (len(sorted_values) - 1) * pct
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return sorted_values[lower]
    lower_value = sorted_values[lower]
    upper_value = sorted_values[upper]
    return lower_value + (upper_value - lower_value) * (position - lower)


def cpu_spin(iterations: int, payload: bytes | None = None) -> str:
    data = payload or b"asyncio-vs-threading"
    digest = data
    for _ in range(iterations):
        digest = hashlib.sha256(digest).digest()
    return digest.hex()


class MemorySampler:
    def __init__(self, process: psutil.Process, interval_seconds: float) -> None:
        self.process = process
        self.interval_seconds = interval_seconds
        self._peak_rss = process.memory_info().rss
        self._stop_event = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def _run(self) -> None:
        while not self._stop_event.wait(self.interval_seconds):
            try:
                rss = self.process.memory_info().rss
            except psutil.Error:
                return
            self._peak_rss = max(self._peak_rss, rss)

    def __enter__(self) -> "MemorySampler":
        self._thread.start()
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self._stop_event.set()
        self._thread.join(timeout=1)

    @property
    def peak_rss_bytes(self) -> int:
        try:
            current = self.process.memory_info().rss
        except psutil.Error:
            current = self._peak_rss
        return max(self._peak_rss, current)


async def delay_handler(request: web.Request) -> web.Response:
    delay = float(request.query.get("delay", "0.1"))
    payload_size = int(request.query.get("payload", "32"))
    await asyncio.sleep(delay)
    return web.json_response(
        {
            "ok": True,
            "delay": delay,
            "payload": "x" * payload_size,
        },
        headers={"Connection": "close"},
    )


async def loopback_server_main(port_queue: mp.Queue[int]) -> None:
    app = web.Application()
    app.router.add_get("/delay", delay_handler)
    runner = web.AppRunner(app, access_log=None)
    await runner.setup()
    site = web.TCPSite(runner, LOCAL_HOST, 0, reuse_address=True, reuse_port=False)
    await site.start()
    sockets = site._server.sockets  # type: ignore[attr-defined]
    if not sockets:
        raise RuntimeError("Loopback server failed to bind a socket")
    port_queue.put(sockets[0].getsockname()[1])
    try:
        while True:
            await asyncio.sleep(3600)
    finally:
        await runner.cleanup()


def _run_loopback_server(port_queue: mp.Queue[int]) -> None:
    asyncio.run(loopback_server_main(port_queue))


class LoopbackServer:
    def __init__(self) -> None:
        self.process: mp.Process | None = None
        self.base_url: str | None = None

    def __enter__(self) -> str:
        queue: mp.Queue[int] = mp.Queue()
        self.process = mp.Process(target=_run_loopback_server, args=(queue,), daemon=True)
        self.process.start()
        port = queue.get(timeout=5)
        self.base_url = f"http://{LOCAL_HOST}:{port}"
        self._wait_until_ready()
        return self.base_url

    def _wait_until_ready(self) -> None:
        if self.base_url is None:
            raise RuntimeError("Loopback server did not start")
        deadline = time.time() + 5
        while time.time() < deadline:
            try:
                with socket.create_connection((LOCAL_HOST, int(self.base_url.rsplit(":", 1)[1])), timeout=0.2):
                    return
            except OSError:
                time.sleep(0.05)
        raise RuntimeError("Loopback server did not become ready")

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        if self.process is not None:
            self.process.terminate()
            self.process.join(timeout=5)


@dataclass
class RunMetrics:
    model: str
    workload: str
    concurrency: int
    operations: int
    repeat_index: int
    runtime_seconds: float
    throughput_ops_per_second: float
    p50_ms: float
    p95_ms: float
    p99_ms: float
    mean_ms: float
    peak_rss_mb: float
    cpu_percent: float
    voluntary_ctx_switches: int
    involuntary_ctx_switches: int
    python_version: str


class BenchmarkRunner:
    def __init__(self, args: argparse.Namespace) -> None:
        self.args = args
        self.process = psutil.Process(os.getpid())

    def build_url(self, base_url: str | None) -> str:
        if self.args.workload == "external-http":
            return self.args.external_url
        if base_url is None:
            raise ValueError("base_url is required for local HTTP workloads")
        return f"{base_url}/delay?delay={self.args.delay_seconds}&payload={self.args.payload_size}"

    async def _async_get_with_retries(self, session: aiohttp.ClientSession, url: str) -> bytes:
        last_error: Exception | None = None
        for attempt in range(self.args.http_retries + 1):
            try:
                async with session.get(url, timeout=self.args.http_timeout_seconds) as response:
                    response.raise_for_status()
                    return await response.read()
            except (aiohttp.ClientError, asyncio.TimeoutError) as error:
                last_error = error
                if attempt == self.args.http_retries:
                    raise
                await asyncio.sleep(self.args.http_backoff_seconds * (attempt + 1))
        if last_error is not None:
            raise last_error
        raise RuntimeError("HTTP request failed without a captured exception")

    def _thread_get_with_retries(self, session: requests.Session, url: str) -> Response:
        last_error: Exception | None = None
        for attempt in range(self.args.http_retries + 1):
            try:
                response = session.get(url, timeout=self.args.http_timeout_seconds)
                response.raise_for_status()
                return response
            except requests.RequestException as error:
                last_error = error
                if attempt == self.args.http_retries:
                    raise
                time.sleep(self.args.http_backoff_seconds * (attempt + 1))
        if last_error is not None:
            raise last_error
        raise RuntimeError("HTTP request failed without a captured exception")

    async def _async_sleep_task(self, semaphore: asyncio.Semaphore, latencies: list[float]) -> None:
        async with semaphore:
            started = time.perf_counter()
            await asyncio.sleep(self.args.delay_seconds)
            latencies.append(time.perf_counter() - started)

    async def _async_http_task(
        self,
        semaphore: asyncio.Semaphore,
        session: aiohttp.ClientSession,
        url: str,
        latencies: list[float],
        mixed: bool,
    ) -> None:
        async with semaphore:
            started = time.perf_counter()
            body = await self._async_get_with_retries(session, url)
            if mixed:
                cpu_spin(self.args.cpu_iterations, body)
            latencies.append(time.perf_counter() - started)

    async def _async_cpu_task(self, semaphore: asyncio.Semaphore, latencies: list[float]) -> None:
        async with semaphore:
            started = time.perf_counter()
            cpu_spin(self.args.cpu_iterations)
            latencies.append(time.perf_counter() - started)

    async def run_asyncio(self, concurrency: int, base_url: str | None) -> list[float]:
        latencies: list[float] = []
        semaphore = asyncio.Semaphore(concurrency)
        workload = self.args.workload
        if workload == "sleep":
            tasks = [self._async_sleep_task(semaphore, latencies) for _ in range(self.args.operations)]
            await asyncio.gather(*tasks)
            return latencies
        if workload == "cpu":
            tasks = [self._async_cpu_task(semaphore, latencies) for _ in range(self.args.operations)]
            await asyncio.gather(*tasks)
            return latencies

        url = self.build_url(base_url)
        connector = aiohttp.TCPConnector(limit=concurrency, limit_per_host=concurrency, force_close=True)
        async with aiohttp.ClientSession(connector=connector) as session:
            mixed = workload == "mixed-http"
            tasks = [
                self._async_http_task(semaphore, session, url, latencies, mixed)
                for _ in range(self.args.operations)
            ]
            await asyncio.gather(*tasks)
        return latencies

    def _thread_sleep_task(self) -> float:
        started = time.perf_counter()
        time.sleep(self.args.delay_seconds)
        return time.perf_counter() - started

    def _thread_http_task(self, session: requests.Session, url: str, mixed: bool) -> float:
        started = time.perf_counter()
        response = self._thread_get_with_retries(session, url)
        body = response.content
        if mixed:
            cpu_spin(self.args.cpu_iterations, body)
        return time.perf_counter() - started

    def _thread_cpu_task(self) -> float:
        started = time.perf_counter()
        cpu_spin(self.args.cpu_iterations)
        return time.perf_counter() - started

    def run_threading(self, concurrency: int, base_url: str | None) -> list[float]:
        workload = self.args.workload
        latencies: list[float] = []
        url = None
        mixed = False
        if workload in {"local-http", "external-http", "mixed-http"}:
            url = self.build_url(base_url)
            mixed = workload == "mixed-http"

        with ThreadPoolExecutor(max_workers=concurrency) as executor:
            if workload == "sleep":
                futures = [executor.submit(self._thread_sleep_task) for _ in range(self.args.operations)]
            elif workload == "cpu":
                futures = [executor.submit(self._thread_cpu_task) for _ in range(self.args.operations)]
            else:
                futures = []
                sessions = [requests.Session() for _ in range(concurrency)]
                try:
                    if url is None:
                        raise ValueError("url is required for HTTP threading workloads")
                    for index in range(self.args.operations):
                        session = sessions[index % len(sessions)]
                        futures.append(executor.submit(self._thread_http_task, session, url, mixed))
                    for future in as_completed(futures):
                        latencies.append(future.result())
                finally:
                    for session in sessions:
                        session.close()
                return latencies

            for future in as_completed(futures):
                latencies.append(future.result())
        return latencies

    def collect_metrics(self, model: str, repeat_index: int, concurrency: int, latencies: list[float], runtime: float) -> RunMetrics:
        cpu_times = self.process.cpu_times()
        ctx_switches = self.process.num_ctx_switches()
        throughput = self.args.operations / runtime if runtime > 0 else 0.0
        latencies_ms = [value * 1000 for value in latencies]
        return RunMetrics(
            model=model,
            workload=self.args.workload,
            concurrency=concurrency,
            operations=self.args.operations,
            repeat_index=repeat_index,
            runtime_seconds=runtime,
            throughput_ops_per_second=throughput,
            p50_ms=percentile(latencies_ms, 0.50),
            p95_ms=percentile(latencies_ms, 0.95),
            p99_ms=percentile(latencies_ms, 0.99),
            mean_ms=statistics.fmean(latencies_ms) if latencies_ms else 0.0,
            peak_rss_mb=0.0,
            cpu_percent=0.0,
            voluntary_ctx_switches=ctx_switches.voluntary,
            involuntary_ctx_switches=ctx_switches.involuntary,
            python_version=sys.version.split()[0],
        )

    def execute_model(self, model: str, repeat_index: int, concurrency: int, base_url: str | None) -> RunMetrics:
        cpu_times_before = self.process.cpu_times()
        ctx_before = self.process.num_ctx_switches()
        with MemorySampler(self.process, self.args.memory_sample_interval) as sampler:
            started = time.perf_counter()
            if model == "asyncio":
                latencies = asyncio.run(self.run_asyncio(concurrency, base_url))
            else:
                latencies = self.run_threading(concurrency, base_url)
            runtime = time.perf_counter() - started
        cpu_times_after = self.process.cpu_times()
        ctx_after = self.process.num_ctx_switches()
        cpu_seconds = (cpu_times_after.user + cpu_times_after.system) - (cpu_times_before.user + cpu_times_before.system)
        cpu_percent = (cpu_seconds / runtime) * 100 if runtime > 0 else 0.0
        latencies_ms = [value * 1000 for value in latencies]
        return RunMetrics(
            model=model,
            workload=self.args.workload,
            concurrency=concurrency,
            operations=self.args.operations,
            repeat_index=repeat_index,
            runtime_seconds=runtime,
            throughput_ops_per_second=self.args.operations / runtime if runtime > 0 else 0.0,
            p50_ms=percentile(latencies_ms, 0.50),
            p95_ms=percentile(latencies_ms, 0.95),
            p99_ms=percentile(latencies_ms, 0.99),
            mean_ms=statistics.fmean(latencies_ms) if latencies_ms else 0.0,
            peak_rss_mb=sampler.peak_rss_bytes / (1024 * 1024),
            cpu_percent=cpu_percent,
            voluntary_ctx_switches=ctx_after.voluntary - ctx_before.voluntary,
            involuntary_ctx_switches=ctx_after.involuntary - ctx_before.involuntary,
            python_version=sys.version.split()[0],
        )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Benchmark asyncio vs threading for I/O-bound Python workloads.")
    parser.add_argument("--workload", choices=["sleep", "local-http", "external-http", "mixed-http", "cpu"], default="sleep")
    parser.add_argument("--model", choices=["asyncio", "threading", "both"], default="both")
    parser.add_argument("--profile", choices=sorted(RUN_PROFILES.keys()), default="quick")
    parser.add_argument("--concurrency", nargs="+", type=int)
    parser.add_argument("--operations", type=int)
    parser.add_argument("--repeats", type=int)
    parser.add_argument("--warmups", type=int)
    parser.add_argument("--delay-seconds", type=float, default=0.1)
    parser.add_argument("--http-timeout-seconds", type=float, default=10.0)
    parser.add_argument("--http-retries", type=int, default=1)
    parser.add_argument("--http-backoff-seconds", type=float, default=0.5)
    parser.add_argument("--external-url", default="https://httpbin.org/delay/0.1")
    parser.add_argument("--cpu-iterations", type=int, default=5000)
    parser.add_argument("--payload-size", type=int, default=64)
    parser.add_argument("--memory-sample-interval", type=float, default=0.01)
    parser.add_argument("--output-csv", type=Path)
    parser.add_argument("--output-json", type=Path)
    args = parser.parse_args()
    profile = RUN_PROFILES[args.profile]
    if args.concurrency is None:
        args.concurrency = profile["concurrency"]
    if args.operations is None:
        args.operations = profile["operations"]
    if args.repeats is None:
        args.repeats = profile["repeats"]
    if args.warmups is None:
        args.warmups = profile["warmups"]
    return args


def ensure_parent(path: Path | None) -> None:
    if path is not None:
        path.parent.mkdir(parents=True, exist_ok=True)


def write_csv(path: Path, results: list[RunMetrics]) -> None:
    ensure_parent(path)
    fieldnames = list(asdict(results[0]).keys())
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for result in results:
            writer.writerow(asdict(result))


def summarize_results(results: list[RunMetrics]) -> list[dict[str, Any]]:
    grouped: dict[tuple[str, str, int], list[RunMetrics]] = {}
    for result in results:
        grouped.setdefault((result.model, result.workload, result.concurrency), []).append(result)

    summaries: list[dict[str, Any]] = []
    for (model, workload, concurrency), runs in sorted(grouped.items()):
        summaries.append(
            {
                "model": model,
                "workload": workload,
                "concurrency": concurrency,
                "runs": len(runs),
                "median_runtime_seconds": statistics.median(run.runtime_seconds for run in runs),
                "median_throughput_ops_per_second": statistics.median(run.throughput_ops_per_second for run in runs),
                "median_p95_ms": statistics.median(run.p95_ms for run in runs),
                "median_peak_rss_mb": statistics.median(run.peak_rss_mb for run in runs),
            }
        )
    return summaries


def write_json(path: Path, results: list[RunMetrics]) -> None:
    ensure_parent(path)
    payload = {
        "environment": {
            "python": sys.version,
            "pid": os.getpid(),
            "platform": os.uname().sysname,
            "ru_maxrss_kb": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        },
        "runs": [asdict(result) for result in results],
        "summary": summarize_results(results),
    }
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def print_summary(results: list[RunMetrics]) -> None:
    print("model,workload,concurrency,runs,median_runtime_s,median_throughput_ops_s,median_p95_ms,median_peak_rss_mb")
    for row in summarize_results(results):
        print(
            f"{row['model']},{row['workload']},{row['concurrency']},{row['runs']},"
            f"{row['median_runtime_seconds']:.4f},{row['median_throughput_ops_per_second']:.2f},"
            f"{row['median_p95_ms']:.2f},{row['median_peak_rss_mb']:.2f}"
        )


def main() -> None:
    args = parse_args()
    runner = BenchmarkRunner(args)
    results: list[RunMetrics] = []
    models = DEFAULT_MODELS if args.model == "both" else [args.model]
    needs_loopback = args.workload in {"local-http", "mixed-http"}

    with LoopbackServer() if needs_loopback else nullcontext(None) as base_url:
        for concurrency in args.concurrency:
            if concurrency < 1:
                raise ValueError("concurrency must be >= 1")
            for warmup_index in range(args.warmups):
                for model in models:
                    runner.execute_model(model, repeat_index=-(warmup_index + 1), concurrency=concurrency, base_url=base_url)
            for repeat_index in range(args.repeats):
                for model in models:
                    result = runner.execute_model(model, repeat_index=repeat_index, concurrency=concurrency, base_url=base_url)
                    results.append(result)

    if not results:
        raise RuntimeError("No benchmark results were produced")
    print_summary(results)
    if args.output_csv:
        write_csv(args.output_csv, results)
    if args.output_json:
        write_json(args.output_json, results)
if __name__ == "__main__":
    main()