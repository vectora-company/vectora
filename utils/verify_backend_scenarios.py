"""Execute versioned, read-only protocol checks against a local backend."""

from __future__ import annotations

import argparse
import http.client
import json
import os
import statistics
import time
from pathlib import Path
from typing import NotRequired, TypedDict
from urllib.parse import urlsplit

from utils.compare_backends import percentile_95

SCENARIOS = (
    Path(__file__).resolve().parents[1]
    / "tests/fixtures/backend-scenarios/protocol-v1.json"
)


class ScenarioResult(TypedDict):
    id: str
    status: str
    samples: NotRequired[int]
    median_ms: NotRequired[float]
    p95_ms: NotRequired[float]


def verify(
    base_url: str, backend: str, count: int, *, auth_required: bool, token: str | None
) -> list[ScenarioResult]:
    """Report checks and latency without retaining response bodies or credentials."""
    address = urlsplit(base_url)
    if (
        address.scheme != "http"
        or address.hostname not in {"localhost", "127.0.0.1", "::1"}
        or address.username
        or address.password
        or address.path not in {"", "/"}
        or address.query
        or address.fragment
        or backend not in {"python", "rust"}
        or count < 1
    ):
        raise ValueError("Use a loopback HTTP origin, a backend and a positive count")
    results: list[ScenarioResult] = []
    for scenario in json.loads(SCENARIOS.read_text())["scenarios"]:
        if backend not in scenario["backends"] or (
            scenario.get("requires_auth") and not auth_required
        ):
            results.append({"id": scenario["id"], "status": "not_applicable"})
            continue
        if scenario["auth"] == "session" and auth_required and not token:
            results.append({"id": scenario["id"], "status": "unsupported"})
            continue
        samples: list[float] = []
        passed = True
        for _ in range(count):
            headers = {"Content-Type": "application/json"}
            if scenario["auth"] == "session" and token:
                headers["Authorization"] = f"Bearer {token}"
            body = json.dumps(scenario["body"]) if "body" in scenario else None
            connection = http.client.HTTPConnection(
                address.hostname, address.port, timeout=15
            )
            start = time.perf_counter()
            try:
                connection.request(
                    scenario["method"], scenario["path"], body=body, headers=headers
                )
                response = connection.getresponse()
                raw = response.read(65537)
                if response.status not in scenario["status"] or len(raw) > 65536:
                    passed = False
                if "fields" in scenario:
                    payload = json.loads(raw)
                    passed &= isinstance(payload, dict) and all(
                        payload.get(k) == v for k, v in scenario["fields"].items()
                    )
                    if scenario["id"] == "protocol.discovery":
                        passed &= (
                            isinstance(payload, dict)
                            and payload.get("backend") == backend
                        )
            except (OSError, ValueError, http.client.HTTPException):
                passed = False
            finally:
                connection.close()
            samples.append((time.perf_counter() - start) * 1000)
        results.append(
            {
                "id": scenario["id"],
                "status": "passed" if passed else "failed",
                "samples": count,
                "median_ms": statistics.median(samples),
                "p95_ms": percentile_95(samples),
            }
        )
    return results


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", required=True)
    parser.add_argument("--backend", choices=("python", "rust"), required=True)
    parser.add_argument("--count", type=int, default=10)
    parser.add_argument("--auth-required", action="store_true")
    args = parser.parse_args()
    results = verify(
        args.url,
        args.backend,
        args.count,
        auth_required=args.auth_required,
        token=os.environ.get("VECTORA_BENCH_TOKEN"),
    )
    print(
        json.dumps(
            {"version": 1, "backend": args.backend, "scenarios": results}, indent=2
        )
    )
    if any(result["status"] in {"failed", "unsupported"} for result in results):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
