#!/usr/bin/env python3
"""Compatibility shim: run the pytest suite.

The tests now live under ``tests/`` and run with ``pytest`` (see
``pyproject.toml``). This keeps the historical ``python selftest.py`` entry
point working by delegating to pytest.

    python selftest.py            # run the whole suite
    python -m pytest              # equivalent, preferred
"""

from __future__ import annotations

import subprocess
import sys


def main() -> int:
    """Run the pytest suite and return its exit code."""
    return subprocess.call([sys.executable, "-m", "pytest"])


if __name__ == "__main__":
    sys.exit(main())
