"""Import the shared fixtures so the sandbox HOME is set for pytest too, and size `-n auto`.

The sandbox itself lives in `helpers.py`, because `make test` runs unittest and never loads
a conftest — and that is the runner the release gate uses (#121).
"""

import importlib.util
import os
from pathlib import Path

import helpers  # noqa: F401

# Several sessions run their modules at once on one machine, each with `-n auto`, and each
# reads the same load average at its start: uncapped, three of them starting together would
# each take every CPU the load leaves free and oversubscribe the machine threefold. Eight is
# what one module's classes use (`--dist loadscope`); the whole suite goes wide through
# `make test`, which has the machine to itself (card 0185's one-at-a-time).
MODULE_RUN_CAP = 8


def pytest_xdist_auto_num_workers():
    """`-n auto` is the CPUs this machine has free now (`tools/run_tests.py`), at most
    MODULE_RUN_CAP; CLAUDE_BP_TEST_JOBS wins over both. The Stop gate passes its own `-n`."""
    path = Path(__file__).resolve().parent.parent / "tools" / "run_tests.py"
    spec = importlib.util.spec_from_file_location("claude_bp_run_tests_conftest", path)
    runner = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runner)
    asked = runner.requested_jobs(None)
    if asked:
        return max(1, asked)
    return min(MODULE_RUN_CAP, runner.free_jobs()[0])
