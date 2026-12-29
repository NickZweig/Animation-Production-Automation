"""Tests for the machine-readable ``--json`` CLI output (agent consumption)."""

from __future__ import annotations

import io
import json
from contextlib import redirect_stdout
from pathlib import Path

from prod_manager import cli


def _run_json(project_root: Path, *argv: str) -> dict:
    """Run the CLI with --json and return the parsed single JSON object."""
    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = cli.main(["--project", str(project_root), *argv])
    data = json.loads(buf.getvalue())
    data["_rc"] = rc
    return data


def test_plan_json_lists_actions(project_root: Path) -> None:
    """`plan organise --json` emits a parseable plan with actions."""
    data = _run_json(project_root, "plan", "organise", "--json")
    assert data["phase"] == "organise"
    assert data["dry_run"] is True
    assert data["plan"]["actions"], "expected organise to propose actions"
    first = data["plan"]["actions"][0]
    assert {"kind", "shot", "summary", "risk", "selected", "payload"} <= set(first)


def test_flag_before_subcommand_also_works(project_root: Path) -> None:
    """`--json` is accepted before the subcommand too."""
    buf = io.StringIO()
    with redirect_stdout(buf):
        cli.main(["--project", str(project_root), "--json", "plan", "create"])
    data = json.loads(buf.getvalue())
    assert data["phase"] == "create"


def test_apply_without_yes_applies_nothing(project_root: Path) -> None:
    """`apply --json` without --yes reports it did not apply and changes nothing."""
    before = sorted(p.name for p in project_root.rglob("*") if p.is_file())
    data = _run_json(project_root, "apply", "organise", "--json")
    assert data["applied"] is False
    assert data.get("reason") == "needs --yes"
    after = sorted(p.name for p in project_root.rglob("*") if p.is_file())
    assert after == before


def test_apply_yes_json_reports_result(project_root: Path) -> None:
    """`apply --yes --json` applies and reports a structured result + journal."""
    data = _run_json(project_root, "apply", "organise", "--yes", "--json")
    assert data["applied"] is True
    report = data["report"]
    assert report["failed"] == 0
    assert report["applied"] > 0
    assert report["journal"]  # a journal path was written


def test_config_json_is_single_object(project_root: Path) -> None:
    """`config --json` emits one object with the expected keys and no stray text."""
    data = _run_json(project_root, "config", "--json")
    assert {"path", "project_root", "database", "token_set", "dry_run"} <= set(data)
