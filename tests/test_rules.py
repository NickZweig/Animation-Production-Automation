"""Regression tests for scanning and the production-manager rule engine."""

from __future__ import annotations

from pathlib import Path

from animprod_core.fsops import register_file_executors, undo_journal
from animprod_core.plan import ExecutorRegistry, apply_plan
from animprod_core.profiles import DEFAULT_PROFILE as PROFILE
from animprod_core.scan import scan_project
from prod_manager.rules.organize import plan_organize
from prod_manager.rules.scaffold import plan_scaffold
from prod_manager.rules.sync import plan_sync
from prod_manager.state import build_states


def test_scan_finds_shots_and_noise(project_root: Path) -> None:
    """Scanning detects both shots, ignores noise, and spots a missing folder."""
    scan = scan_project(project_root, PROFILE)
    assert sorted(scan.shots) == ["A00001", "A00002"]
    assert scan.shots["A00002"].folders["1_Layout"].ignored >= 1
    assert scan.shots["A00002"].missing_folders == ["Renders"]
    assert len(scan.shots["A00001"].evidence(PROFILE.stage_by_key("paint"))) == 1


def test_scaffold_proposes_missing_folder(project_root: Path) -> None:
    """Scaffolding proposes the one missing folder, additively."""
    scan = scan_project(project_root, PROFILE)
    states = build_states(scan, [], PROFILE)
    plan = plan_scaffold(states, scan, PROFILE)
    assert [a.summary for a in plan.actions] == ["Create SH_A00002/Renders/"]
    assert {a.risk for a in plan.actions} == {"safe"}


def test_organize_routes_and_renames(project_root: Path) -> None:
    """Organising routes misfiled/loose/wrong-shot files and fixes legacy names."""
    scan = scan_project(project_root, PROFILE)
    plan = plan_organize(scan, PROFILE)
    summaries = sorted(a.summary for a in plan.actions)
    assert any("Misc/LIZARDS_SH_A00001_V01.aep -> 5_Composite/" in s for s in summaries)
    assert any("LIZARDS_SH_A00001_V01.mp4 -> Exports/" in s for s in summaries)
    assert any("-> SH_A00001/Exports/" in s for s in summaries)
    assert any("LIZARDS_SH_A00002_V01.tvpp" in s for s in summaries)
    assert any("-> LIZARDS_SH_A00001A_V02.tvpp" in s for s in summaries)
    # Frames are never renamed.
    assert not any("SH_A00001_001.tif" in a.summary for a in plan.actions)


def test_apply_is_reversible(project_root: Path) -> None:
    """Dry run changes nothing; a real apply is fully undone by the journal."""
    root = project_root
    scan = scan_project(root, PROFILE)
    plan = plan_organize(scan, PROFILE)
    registry = register_file_executors(ExecutorRegistry())
    journal_dir = root / "_journals"

    before = sorted(str(p.relative_to(root)) for p in root.rglob("*") if p.is_file())

    report = apply_plan(plan, registry, dry_run=True, journal_dir=journal_dir)
    after_dry = sorted(str(p.relative_to(root)) for p in root.rglob("*") if p.is_file())
    assert after_dry == before
    assert report.applied == 0

    expected = len(plan.selected_actions)
    report = apply_plan(
        plan, registry, dry_run=False, journal_dir=journal_dir, stamp="selftest"
    )
    assert (report.applied, report.failed) == (expected, 0)
    moved = sorted(str(p.relative_to(root)) for p in root.rglob("*") if p.is_file())
    assert moved != before

    undone = undo_journal(journal_dir / "journal-selftest.jsonl")
    restored = sorted(
        str(p.relative_to(root))
        for p in root.rglob("*")
        if p.is_file() and "_journals" not in str(p)
    )
    assert undone == report.applied
    assert restored == before


class _FakeRow:
    """Minimal stand-in for a Notion tracker row."""

    def __init__(self, title: str, values: dict) -> None:
        """Store the row's title and its property values."""
        self.title = title
        self.page_id = "page-" + title
        self.asset_letter = None
        self._values = values

    def get(self, prop: str):
        """Return the stored value for ``prop`` (or None)."""
        return self._values.get(prop)


def test_sync_never_touches_terminal_value(project_root: Path) -> None:
    """A terminal decision value (CUT) is never proposed for change."""
    scan = scan_project(project_root, PROFILE)
    states = build_states(scan, [], PROFILE)
    states["A00001"].rows = [_FakeRow("SH_A00001", {"PAINT": "CUT"})]
    plan = plan_sync(states, PROFILE)
    assert not any(a.payload.get("prop") == "PAINT" for a in plan.actions)


def test_sync_promotes_started_only(project_root: Path) -> None:
    """Files present + 'Not started' proposes 'In progress', not 'Done'."""
    scan = scan_project(project_root, PROFILE)
    states = build_states(scan, [], PROFILE)
    states["A00001"].rows = [_FakeRow("SH_A00001", {"PAINT": "Not started"})]
    plan = plan_sync(states, PROFILE)
    paint = [a for a in plan.actions if a.payload.get("prop") == "PAINT"]
    assert [a.payload["value"] for a in paint] == ["In progress"]


def test_sync_reports_downgrade_without_proposing(project_root: Path) -> None:
    """A 'Done' claim with no evidence is reported, never downgraded."""
    scan = scan_project(project_root, PROFILE)
    states = build_states(scan, [], PROFILE)
    states["A00001"].rows = [_FakeRow("SH_A00001", {"CLEAN": "Done"})]
    plan = plan_sync(states, PROFILE)
    assert not any(a.payload.get("prop") == "CLEAN" for a in plan.actions)
    assert any("CLEAN" in note for note in plan.notes)
