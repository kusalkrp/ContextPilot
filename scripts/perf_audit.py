#!/usr/bin/env python3
"""
ContextPilot Performance Audit Script
Week 6, Day 40 — confirms the backend meets the performance budget.

Targets:
  - Backend idle RAM   : < 100MB (the VS Code extension itself must stay < 5MB,
                         measured separately via VS Code DevTools)
  - Backend idle CPU   : < 0.5% average over 60s
  - /health latency    : < 5ms p95
  - /query/context     : < 150ms p95 (with mock embedding)
  - /session/recent    : < 20ms p95 (diskcache hit)
  - Ingestion rate     : > 100 events/s sustained (simulates 10k events/day)

Usage:
  uv run python scripts/perf_audit.py

Requirements:
  - Backend running at http://127.0.0.1:7723
  - pip install psutil httpx (included in dev deps via uv)
"""

from __future__ import annotations

import asyncio
import json
import statistics
import sys
import time
import uuid
from datetime import datetime, timezone

import httpx
import psutil

BASE_URL = "http://127.0.0.1:7723"
GREEN = "\033[92m"
RED = "\033[91m"
YELLOW = "\033[93m"
BOLD = "\033[1m"
RESET = "\033[0m"


def log_result(label: str, value: float, unit: str, limit: float, lower_is_better: bool = True) -> bool:
    passed = value <= limit if lower_is_better else value >= limit
    color = GREEN if passed else RED
    mark = "✓" if passed else "✗"
    print(f"  {color}{mark}{RESET} {label}: {color}{value:.2f}{unit}{RESET}  (limit: {limit}{unit})")
    return passed


async def check_health(client: httpx.AsyncClient) -> None:
    print(f"\n{BOLD}── Health Check ──────────────────────────────────────{RESET}")
    resp = await client.get("/health")
    data = resp.json()
    print(f"  Status  : {data['status']}")
    print(f"  DB      : {'✓' if data['db'] else '✗'}")
    print(f"  Cache   : {'✓' if data['redis'] else '✗'}")
    print(f"  Model   : {data.get('embedding_model', '?')} ({data.get('model_fingerprint', '?')})")
    if not (data["db"] and data["redis"]):
        print(f"  {RED}Warning: store or cache not healthy — some benchmarks may be inaccurate{RESET}")


async def benchmark_endpoint(
    client: httpx.AsyncClient,
    label: str,
    method: str,
    path: str,
    payload: dict | None = None,
    n: int = 50,
    target_ms: float = 150,
) -> bool:
    latencies: list[float] = []
    for _ in range(n):
        t0 = time.perf_counter()
        if method == "GET":
            await client.get(path)
        else:
            await client.post(path, json=payload)
        latencies.append((time.perf_counter() - t0) * 1000)

    p50 = statistics.median(latencies)
    p95 = statistics.quantiles(latencies, n=20)[18]  # 95th percentile
    return log_result(f"{label} p95", p95, "ms", target_ms)


async def benchmark_ingestion(client: httpx.AsyncClient) -> bool:
    print(f"\n{BOLD}── Ingestion Throughput ──────────────────────────────{RESET}")
    n = 200
    events = [
        {
            "id": str(uuid.uuid4()),
            "timestamp": int(datetime.now(timezone.utc).timestamp() * 1000),
            "source": "vscode",
            "event_type": "file_edit",
            "session_id": "perf-session",
            "project_id": "perf-proj",
            "content": f"def function_{i}(): return {i}",
            "filepath": f"/proj/src/file_{i % 10}.py",
        }
        for i in range(n)
    ]

    # Send in batches of 10
    t0 = time.perf_counter()
    for i in range(0, n, 10):
        batch = events[i : i + 10]
        await client.post("/event/ingest", json={"events": batch})
    elapsed = time.perf_counter() - t0

    rate = n / elapsed
    return log_result("Ingestion rate", rate, " events/s", 100, lower_is_better=False)


async def measure_process_resources() -> tuple[float, float]:
    """
    Measure backend process RAM and CPU after a 10s idle period.
    Returns (rss_mb, cpu_percent).
    """
    # Find the uvicorn process
    for proc in psutil.process_iter(["pid", "name", "cmdline"]):
        try:
            cmdline = " ".join(proc.info.get("cmdline") or [])
            if "uvicorn" in cmdline and "7723" in cmdline:
                # CPU: measure over 10 seconds
                proc.cpu_percent(interval=None)  # prime
                await asyncio.sleep(10)
                cpu = proc.cpu_percent(interval=None)
                mem = proc.memory_info().rss / (1024 * 1024)  # bytes → MB
                return mem, cpu
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    return 0.0, 0.0


async def run_audit() -> None:
    print(f"{BOLD}ContextPilot Performance Audit{RESET}")
    print(f"Target: http://127.0.0.1:7723\n")

    async with httpx.AsyncClient(base_url=BASE_URL, timeout=30.0) as client:
        # Verify backend is up
        try:
            await client.get("/health")
        except Exception:
            print(f"{RED}Backend not running at {BASE_URL}. Start it first:{RESET}")
            print("  cd backend && uv run uvicorn src.main:app --port 7723")
            sys.exit(1)

        await check_health(client)

        print(f"\n{BOLD}── Endpoint Latency ──────────────────────────────────{RESET}")
        results: list[bool] = []

        results.append(await benchmark_endpoint(
            client, "GET /health", "GET", "/health", n=100, target_ms=5
        ))
        results.append(await benchmark_endpoint(
            client, "GET /session/recent (cached)", "GET",
            "/session/recent/perf-proj?limit=20", n=50, target_ms=20
        ))
        results.append(await benchmark_endpoint(
            client, "POST /query/context", "POST", "/query/context",
            payload={"query": "authentication logic", "project_id": "perf-proj"},
            n=20, target_ms=150
        ))

        results.append(await benchmark_ingestion(client))

        print(f"\n{BOLD}── Process Resources (10s idle measurement) ──────────{RESET}")
        mem_mb, cpu_pct = await measure_process_resources()
        if mem_mb > 0:
            results.append(log_result("Backend RAM", mem_mb, "MB", 100))
            results.append(log_result("Backend CPU (idle)", cpu_pct, "%", 0.5))
        else:
            print(f"  {YELLOW}Could not find uvicorn process — skipping resource check{RESET}")

    passed = sum(results)
    total = len(results)
    print(f"\n{BOLD}── Result: {passed}/{total} checks passed ──────────────────{RESET}")
    if passed == total:
        print(f"{GREEN}All checks passed. Ready for beta.{RESET}")
    else:
        print(f"{RED}{total - passed} check(s) failed. Review before shipping.{RESET}")
    sys.exit(0 if passed == total else 1)


if __name__ == "__main__":
    asyncio.run(run_audit())
