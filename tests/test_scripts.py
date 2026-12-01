import subprocess
import sys

import pytest

from scripts.evaluate_thresholds import compute_rates


def test_compute_rates_separates_far_and_frr():
    [(threshold, far, frr)] = compute_rates([0.9, 0.6, 0.4], [0.1, 0.45], [0.5])
    assert threshold == 0.5
    assert far == pytest.approx(0.0)
    assert frr == pytest.approx(1 / 3)
    [(_, far, frr)] = compute_rates([0.9, 0.6, 0.4], [0.1, 0.55], [0.5])
    assert far == pytest.approx(0.5)


def test_compute_rates_boundary_counts_as_accept():
    [(_, far, frr)] = compute_rates([0.5], [0.5], [0.5])
    assert far == 1.0 and frr == 0.0


def test_compute_rates_empty_lists():
    [(_, far, frr)] = compute_rates([], [], [0.5])
    assert far == 0.0 and frr == 0.0


@pytest.mark.parametrize("script", ["scripts/ws_test_client.py", "scripts/evaluate_thresholds.py"])
def test_scripts_show_help(script):
    result = subprocess.run(  # noqa: S603 (sabit betik yolları)
        [sys.executable, script, "--help"], capture_output=True, text=True, timeout=60
    )
    assert result.returncode == 0, result.stderr
