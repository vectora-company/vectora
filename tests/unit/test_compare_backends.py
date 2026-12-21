"""Tests for deterministic backend benchmark statistics."""

import pytest

from utils.compare_backends import Snapshot, percentile_95


def test_percentile_uses_nearest_rank() -> None:
    assert percentile_95(list(range(1, 21))) == 19
    assert percentile_95([3.5]) == 3.5


def test_percentile_requires_samples() -> None:
    with pytest.raises(ValueError):
        percentile_95([])


def test_sampler_rejects_nonlocal_origins() -> None:
    from utils.compare_backends import sample_backend

    with pytest.raises(ValueError, match="loopback"):
        sample_backend("https://example.com", 1)


def test_comparison_reports_capability_changes() -> None:
    from utils.compare_backends import compare_snapshots

    baseline: Snapshot = {"backend": "python", "endpoints": {}, "capabilities": {}}
    candidate: Snapshot = {
        "backend": "rust",
        "endpoints": {},
        "capabilities": {"engine.contracts": {"implemented": True}},
    }
    result = compare_snapshots(baseline, candidate)
    assert result["capability_differences"]["engine.contracts"]["baseline"] is None
