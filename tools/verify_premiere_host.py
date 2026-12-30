#!/usr/bin/env python3
"""Standalone smoke test for the Premiere ExtendScript host (issue #11).

Launches Premiere Pro through the very same ``run_premiere`` bridge the
edit-export feature uses, runs a trivial script, and confirms the result-file
handshake came back -- i.e. that ``DoScriptFile`` actually executes scripts on
this machine's installed Premiere. Pass a rough-cut ``.prproj`` to also probe
the fragile sequence-duplication call (``clone()`` vs the QE-DOM fallback)
against a real sequence.

Usage
-----
    python tools/verify_premiere_host.py [path/to/rough_cut.prproj]

This opens Premiere Pro. Nothing is saved: with a project argument the probe
leaves an in-memory duplicate sequence behind, so close the project without
saving when you are done.
"""

from __future__ import annotations

import sys
from pathlib import Path

from animprod_core.dcc.apps import resolve_app_name
from lizards_automation.adobe import premiere_edit
from lizards_automation.project_profile import DEFAULT_PROFILE


def _value(lines: list, prefix: str) -> str:
    """Return the text after ``prefix`` in the first matching report line.

    Parameters
    ----------
    lines : list of str
        The report lines Premiere wrote.
    prefix : str
        The line prefix to look for, e.g. ``"VERSION:"``.

    Returns
    -------
    str
        The remainder of the first matching line, or ``""`` if none matched.
    """
    for line in lines:
        if line.startswith(prefix):
            return line[len(prefix):]
    return ""


def main(argv: list) -> int:
    """Run the Premiere host smoke test and print a verdict.

    Parameters
    ----------
    argv : list of str
        Command-line arguments; an optional first item is a ``.prproj`` path.

    Returns
    -------
    int
        ``0`` if the ``DoScriptFile`` handshake succeeded, non-zero otherwise.
    """
    prproj = Path(argv[0]).expanduser() if argv else None
    if prproj is not None and not prproj.is_file():
        print(f"ERROR: no such project file: {prproj}")
        return 2

    app_name = resolve_app_name(DEFAULT_PROFILE.premiere_app_name, "premiere")
    print(f"Premiere app resolved to: {app_name}")
    print("Launching Premiere and running the probe script (this opens Premiere)…")
    result = premiere_edit.probe_premiere_host(DEFAULT_PROFILE, prproj)

    print("\n--- Premiere report ---")
    print(result)
    print("--- end report ---\n")

    lines = result.splitlines()
    if not any(line.startswith("HANDSHAKE:ok") for line in lines):
        print(
            "VERDICT: FAIL — no handshake. DoScriptFile did not run the script "
            "(or Premiere wrote no result file). The live edit-export path "
            "cannot be trusted on this setup; see run_premiere in "
            "animprod_core/dcc/extendscript.py for the alternative routes."
        )
        return 1

    version = _value(lines, "VERSION:") or "unknown"
    print(f"VERDICT: DoScriptFile handshake OK (Premiere {version}).")

    if prproj is None:
        print("Re-run with a rough-cut .prproj path to also verify sequence duplication.")
        return 0

    method = _value(lines, "DUPMETHOD:")
    if method in ("clone", "qe"):
        print(f"Sequence duplication works via {method}().")
        print("The live edit-export path looks trustworthy. "
              "Close Premiere without saving.")
        return 0
    print(
        "Sequence duplication did NOT work (neither clone() nor the QE "
        "fallback). Placement (step 4) would fail — note this on issue #54."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
