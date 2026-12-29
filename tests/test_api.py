"""Tests for the documented programmatic API (headless, no GUI)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import animprod_core
from animprod_core import (
    DEFAULT_PROFILE,
    ExecutorRegistry,
    apply_plan,
    register_file_executors,
    scan_project,
    undo_journal,
)
from prod_manager.service import ProdManager


def test_public_surface_is_exported() -> None:
    """The curated names are importable straight off the package."""
    for name in ("scan_project", "apply_plan", "Plan", "Action", "ApplyReport",
                 "register_file_executors", "undo_journal", "DEFAULT_PROFILE"):
        assert hasattr(animprod_core, name), name
        assert name in animprod_core.__all__


def test_core_imports_without_pyside6() -> None:
    """Importing the core must not drag in the GUI toolkit."""
    code = "import animprod_core, sys; sys.exit(1 if 'PySide6' in sys.modules else 0)"
    assert subprocess.run([sys.executable, "-c", code]).returncode == 0


def test_low_level_scan_plan_apply_undo(project_root: Path) -> None:
    """scan -> plan -> apply(dry) -> apply(real) -> undo, via the primitives."""
    scan = scan_project(project_root, DEFAULT_PROFILE)
    assert "A00001" in scan.shots

    from prod_manager.rules.organize import plan_organize
    plan = plan_organize(scan, DEFAULT_PROFILE)
    assert plan.actions

    registry = register_file_executors(ExecutorRegistry())
    before = sorted(p.name for p in project_root.rglob("*") if p.is_file())

    dry = apply_plan(plan, registry, dry_run=True)
    assert dry.applied == 0
    assert sorted(p.name for p in project_root.rglob("*") if p.is_file()) == before

    report = apply_plan(plan, registry, dry_run=False, journal_dir=project_root / "_j")
    assert report.applied > 0 and report.failed == 0

    undone = undo_journal(Path(report.journal_path))
    assert undone == report.applied


def test_prodmanager_open_is_in_memory(project_root: Path) -> None:
    """ProdManager.open() drives the engine without touching stored config."""
    mgr = ProdManager.open(str(project_root), dry_run=True)
    mgr.refresh(with_notion=False)
    assert mgr.states  # scanned the sample project

    plan = mgr.plan_organise()
    assert plan.actions

    # dry_run default means a plain apply previews only
    report = mgr.apply(plan)
    assert report.applied == 0
    assert report.dry_run is True
