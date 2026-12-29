"""Tests for replaying and exporting an applied-action journal."""

from __future__ import annotations

from pathlib import Path

from animprod_core import history
from animprod_core.fsops import register_file_executors, undo_journal
from animprod_core.plan import ExecutorRegistry, apply_plan
from animprod_core.profiles import DEFAULT_PROFILE as PROFILE
from animprod_core.scan import scan_project
from prod_manager.rules.organize import plan_organize


def _tree(root: Path) -> list:
    """Sorted list of files under *root*, excluding journal folders."""
    return sorted(
        str(p.relative_to(root))
        for p in root.rglob("*")
        if p.is_file() and "_journals" not in str(p)
    )


def _apply_organize(project_root: Path, stamp: str) -> Path:
    """Apply the organise plan for real and return the journal path."""
    registry = register_file_executors(ExecutorRegistry())
    plan = plan_organize(scan_project(project_root, PROFILE), PROFILE)
    report = apply_plan(
        plan,
        registry,
        dry_run=False,
        journal_dir=project_root / "_journals",
        stamp=stamp,
    )
    assert report.applied > 0
    return Path(report.journal_path)


def test_replay_round_trips(project_root: Path) -> None:
    """apply -> undo -> replay reproduces the exact same tree."""
    journal = _apply_organize(project_root, "run1")
    applied_tree = _tree(project_root)

    # Undo restores the original tree...
    undo_journal(journal)
    assert _tree(project_root) != applied_tree

    # ...and replaying the journal reproduces the applied result exactly.
    registry = register_file_executors(ExecutorRegistry())
    report = history.replay(
        journal,
        registry,
        dry_run=False,
        journal_dir=project_root / "_journals",
        stamp="replay1",
    )
    assert report.failed == 0
    assert _tree(project_root) == applied_tree


def test_replay_dry_run_changes_nothing(project_root: Path) -> None:
    """A dry-run replay reports actions but touches nothing."""
    journal = _apply_organize(project_root, "run2")
    undo_journal(journal)
    before = _tree(project_root)

    registry = register_file_executors(ExecutorRegistry())
    report = history.replay(journal, registry, dry_run=True)
    assert report.applied == 0
    assert _tree(project_root) == before


def test_to_shell_script_reproduces_ops(project_root: Path) -> None:
    """The exported script has a shell line per filesystem action."""
    journal = _apply_organize(project_root, "run3")
    records = history.load_journal(journal)
    script = history.to_shell_script(records)

    assert script.startswith("#!/bin/sh")
    move_records = [r for r in records if r["kind"] in ("move", "rename")]
    assert move_records, "expected the organise plan to move/rename something"
    assert script.count("\nmv ") == len(move_records)
    # Every moved file's destination appears in the script.
    for record in move_records:
        assert record["payload"]["dest"] in script


def test_records_to_plan_mirrors_journal(project_root: Path) -> None:
    """Rebuilt actions match the recorded kinds, one-for-one."""
    journal = _apply_organize(project_root, "run4")
    records = history.load_journal(journal)
    plan = history.records_to_plan(records)
    assert [a.kind for a in plan.actions] == [r["kind"] for r in records]
    assert all(a.is_pending and a.selected for a in plan.actions)
