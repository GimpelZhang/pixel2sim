"""Environment guards for grid/gate tests that read archived /mnt/E data."""

from __future__ import annotations

from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def _skip_gate_baseline_tests_without_data_mount(request):
    """Skip legacy gate baseline-consistency tests when /mnt/E is not mounted.

    Phase 13/14 gate test files are frozen historical artifacts; rather than
    editing them (which would invalidate their frozen manifests), skip those
    tests cleanly on machines where the archived baseline files are absent.
    """
    if request.node.name != "test_gate_consistency_with_baseline_file":
        return
    if not Path("/mnt/E/pixel2sim").exists():
        pytest.skip("archived /mnt/E pixel2sim baselines are not mounted")
