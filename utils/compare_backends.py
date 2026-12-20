"""Capture and compare read-only backend protocol and latency measurements."""

from __future__ import annotations

import argparse
import contextlib
import http.client
import json
import os
import statistics
import time
from pathlib import Path
from typing import TypedDict
from urllib.parse import urlsplit

ENDPOINTS = ("/health/live", "/health/ready", "/protocol/capabilities")


class Measurement(TypedDict):
    status: int
    samples: int
    median_ms: float
    p95_ms: float


class Snapshot(TypedDict):
    backend: str
    endpoints: dict[str, Measurement]
    capabilities: dict[str, dict[str, bool | None]]


def percentile_95(samples: list[float]) -> float:
    """Return the nearest-rank 95th percentile."""
    if not samples:
        raise ValueError("At least one sample is required")
    return sorted(samples)[(95 * len(samples) + 99) // 100 - 1]


def sample_backend(base_url: str, count: int) -> Snapshot:
    """Measure GET requests without recording credentials or response bodies."""
    if count < 1:
        raise ValueError("Count must be positive")
    address = urlsplit(base_url)
    if (
        address.scheme != "http"
        or address.hostname not in ("localhost", "127.0.0.1", "::1")
        or address.username
        or address.password
        or address.path not in ("", "/")
        or address.query
        or address.fragment
    ):
        raise ValueError("URL must be a loopback HTTP origin")
    token = os.environ.get("VECTORA_BENCH_TOKEN")
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    result: Snapshot = {"backend": "unknown", "endpoints": {}, "capabilities": {}}
    for endpoint in ENDPOINTS:
        samples: list[float] = []
        status = 0
        for _ in range(count):
            start = time.perf_counter()
            try:
                with contextlib.closing(
                    http.client.HTTPConnection(
                        address.hostname, address.port, timeout=15
                    )
                ) as connection:
                    connection.request("GET", endpoint, headers=headers)
                    response = connection.getresponse()
                    status = response.status
                    body = response.read()
                if status != 200:
                    break
                if endpoint == "/protocol/capabilities":
                    discovery = json.loads(body)
                    result["backend"] = str(discovery["backend"])
                    result["capabilities"] = {
                        entry["id"]: {
                            key: entry[key]
                            for key in (
                                "implemented",
                                "installed",
                                "configured",
                                "authorized",
                            )
                        }
                        for entry in discovery["capabilities"]
                    }
            except (OSError, ValueError, KeyError, http.client.HTTPException):
                status = 0
                break
            samples.append((time.perf_counter() - start) * 1000)
        if samples:
            result["endpoints"][endpoint] = {
                "status": status,
                "samples": len(samples),
                "median_ms": statistics.median(samples),
                "p95_ms": percentile_95(samples),
            }
        else:
            result["endpoints"][endpoint] = {
                "status": status,
                "samples": 0,
                "median_ms": 0,
                "p95_ms": 0,
            }
    return result


class Comparison(TypedDict):
    baseline: str
    candidate: str
    latency: dict[str, dict[str, float | Measurement | None]]
    capability_differences: dict[str, dict[str, dict[str, bool | None] | None]]


def compare_snapshots(baseline: Snapshot, candidate: Snapshot) -> Comparison:
    """Compare only successful measurements and list capability differences."""
    endpoints: dict[str, dict[str, float | Measurement | None]] = {}
    for name in ENDPOINTS:
        before = baseline["endpoints"].get(name)
        after = candidate["endpoints"].get(name)
        if before and after and before["samples"] and after["samples"]:
            endpoints[name] = {
                "median_delta_ms": after["median_ms"] - before["median_ms"],
                "p95_delta_ms": after["p95_ms"] - before["p95_ms"],
            }
        else:
            endpoints[name] = {"baseline": before, "candidate": after}
    ids = baseline["capabilities"].keys() | candidate["capabilities"].keys()
    differences = {
        key: {
            "baseline": baseline["capabilities"].get(key),
            "candidate": candidate["capabilities"].get(key),
        }
        for key in sorted(ids)
        if baseline["capabilities"].get(key) != candidate["capabilities"].get(key)
    }
    return {
        "baseline": baseline["backend"],
        "candidate": candidate["backend"],
        "latency": endpoints,
        "capability_differences": differences,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    sample = commands.add_parser("sample")
    sample.add_argument("--url", required=True)
    sample.add_argument("--output", type=Path, required=True)
    sample.add_argument("--count", type=int, default=20)
    compare = commands.add_parser("compare")
    compare.add_argument("baseline", type=Path)
    compare.add_argument("candidate", type=Path)
    args = parser.parse_args()
    if args.command == "sample":
        args.output.write_text(
            json.dumps(sample_backend(args.url, args.count), indent=2) + "\n"
        )
    else:
        baseline = json.loads(args.baseline.read_text())
        candidate = json.loads(args.candidate.read_text())
        print(json.dumps(compare_snapshots(baseline, candidate), indent=2))


if __name__ == "__main__":
    main()
