"""Unit tests for the edit-export orchestration and AE render bridge (#11)."""

from __future__ import annotations

from pathlib import Path

import pytest

from lizards_automation import edit_pipeline
from lizards_automation.adobe import edit_export
from lizards_automation.models import NotionInfo, Shot
from lizards_automation.notion import NotionClient, NotionRow
from lizards_automation.project_profile import DEFAULT_PROFILE as LIZ


def _shot(root: Path, code: str = "A00006", *, ready: bool = True) -> Shot:
    """Build a shot folder on disk with a Notion snapshot."""
    folder = root / f"SH_{code}"
    folder.mkdir(parents=True, exist_ok=True)
    notion = NotionInfo(found=True, edit_ready=ready)
    return Shot(base_code=code, folder=folder, notion=notion)


# ---- resolve_main_aep -----------------------------------------------------
def test_resolve_main_aep_picks_highest_version(tmp_path: Path) -> None:
    """The highest-version .aep in the composite folder wins."""
    shot = _shot(tmp_path)
    comp = shot.folder / LIZ.composite_subfolder
    comp.mkdir()
    for name in ("SH_A00006_v001.aep", "SH_A00006_v003.aep", "SH_A00006_v002.aep"):
        (comp / name).write_text("x")
    (comp / "notes.txt").write_text("x")  # decoy
    found = edit_pipeline.resolve_main_aep(shot, LIZ)
    assert found is not None
    assert found.name == "SH_A00006_v003.aep"


def test_resolve_main_aep_single_unversioned(tmp_path: Path) -> None:
    """A lone unversioned .aep still resolves."""
    shot = _shot(tmp_path)
    comp = shot.folder / LIZ.composite_subfolder
    comp.mkdir()
    (comp / "SH_A00006.aep").write_text("x")
    found = edit_pipeline.resolve_main_aep(shot, LIZ)
    assert found is not None and found.name == "SH_A00006.aep"


def test_resolve_main_aep_none_when_empty(tmp_path: Path) -> None:
    """No .aep (or no composite folder) yields None rather than raising."""
    shot = _shot(tmp_path)
    assert edit_pipeline.resolve_main_aep(shot, LIZ) is None
    (shot.folder / LIZ.composite_subfolder).mkdir()
    assert edit_pipeline.resolve_main_aep(shot, LIZ) is None


# ---- next_export_path -----------------------------------------------------
def test_next_export_path_starts_at_v01(tmp_path: Path) -> None:
    """An empty Exports folder yields version 01."""
    shot = _shot(tmp_path)
    out = edit_pipeline.next_export_path(shot, LIZ)
    assert out.name == "SH_A00006_V01.mp4"
    assert out.parent.name == LIZ.exports_subfolder


def test_next_export_path_increments_past_existing(tmp_path: Path) -> None:
    """The next version is one past the highest existing MP4."""
    shot = _shot(tmp_path)
    exports = shot.folder / LIZ.exports_subfolder
    exports.mkdir()
    (exports / "SH_A00006_V01.mp4").write_text("x")
    (exports / "SH_A00006_V03.mp4").write_text("x")
    (exports / "SH_A00006_V02.mov").write_text("x")  # different suffix, ignored
    out = edit_pipeline.next_export_path(shot, LIZ)
    assert out.name == "SH_A00006_V04.mp4"


# ---- build_render_script --------------------------------------------------
def test_build_render_script_embeds_values(tmp_path: Path) -> None:
    """The generated .jsx carries the comp folder, code, output and template."""
    script = edit_export.build_render_script(
        aep=Path("/p/SH_A00006.aep"),
        comp_folder="01_Animation",
        shot_code="A00006",
        out_mp4=Path("/p/Exports/SH_A00006_V01.mp4"),
        output_module="H.264 - preset",
        result_file=Path("/tmp/r.txt"),
    )
    assert '"01_Animation"' in script
    assert '"A00006"' in script
    assert "SH_A00006_V01.mp4" in script
    assert "H.264 - preset" in script
    assert "renderQueue" in script


# ---- run_edit_export ------------------------------------------------------
def _block_ae(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make any real AE render call fail the test if reached."""
    def _boom(*a: object, **k: object) -> str:
        raise AssertionError("render_comp_to_mp4 must not run in dry-run")
    monkeypatch.setattr(edit_export, "render_comp_to_mp4", _boom)


def test_run_edit_export_dry_run_plans_without_rendering(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Dry-run resolves the AEP and plans the MP4 but runs no AE scripting."""
    _block_ae(monkeypatch)
    shot = _shot(tmp_path)
    comp = shot.folder / LIZ.composite_subfolder
    comp.mkdir()
    (comp / "SH_A00006_v002.aep").write_text("x")
    logs: list = []
    res = edit_pipeline.run_edit_export(shot, dry_run=True, log=logs.append)
    assert res.success and not res.skipped and res.error is None
    assert res.aep is not None and res.aep.name == "SH_A00006_v002.aep"
    assert res.mp4 is not None and res.mp4.name == "SH_A00006_V01.mp4"
    assert any("DRY RUN" in line for line in logs)


def test_run_edit_export_skips_when_not_ready(tmp_path: Path) -> None:
    """A shot not flagged ready for edit is skipped, not rendered."""
    shot = _shot(tmp_path, ready=False)
    res = edit_pipeline.run_edit_export(shot, dry_run=True)
    assert res.skipped and not res.success
    assert res.aep is None


def test_run_edit_export_errors_without_aep(tmp_path: Path) -> None:
    """A ready shot with no composited .aep yields a clear error."""
    shot = _shot(tmp_path)
    res = edit_pipeline.run_edit_export(shot, dry_run=True)
    assert res.error is not None and "No .aep" in res.error
    assert not res.success


def test_run_edit_export_live_calls_render(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With dry_run off, the render bridge is invoked and the MP4 is checked."""
    shot = _shot(tmp_path)
    comp = shot.folder / LIZ.composite_subfolder
    comp.mkdir()
    (comp / "SH_A00006.aep").write_text("x")

    calls: list = []

    def _fake_render(aep: Path, folder: str, code: str, out: Path, profile: object) -> str:
        calls.append((aep, folder, code, out))
        out.write_bytes(b"\x00")  # simulate the rendered file appearing
        return "COMP:main\nRENDERED:" + str(out)

    monkeypatch.setattr(edit_export, "render_comp_to_mp4", _fake_render)
    res = edit_pipeline.run_edit_export(shot, dry_run=False, log=lambda _m: None)
    assert res.success and res.error is None
    assert len(calls) == 1 and calls[0][1] == LIZ.ae_main_comp_folder
    assert res.mp4 is not None and res.mp4.exists()
    assert not res.warnings  # file present => no "missing MP4" warning


# ---- Notion ready-for-edit aggregation ------------------------------------
def test_build_index_sets_edit_ready(monkeypatch: pytest.MonkeyPatch) -> None:
    """A row at the edit-ready value flags the shot ready for edit."""
    client = NotionClient.__new__(NotionClient)  # skip __init__ (no network)
    client.fields = LIZ.notion

    def _rows() -> list:
        return [
            NotionRow(
                shot_raw="SH_A00006",
                base_code="A00006",
                asset_letter=None,
                bgs=[],
                bg_animated=False,
                queue_value="Done",
                ae_comp_value="Done",
                edit_ready_value="Done",
            ),
            NotionRow(
                shot_raw="SH_A00007",
                base_code="A00007",
                asset_letter=None,
                bgs=[],
                bg_animated=False,
                queue_value="Done",
                ae_comp_value="Done",
                edit_ready_value=None,
            ),
        ]

    monkeypatch.setattr(client, "fetch_rows", _rows)
    index = client.build_index()
    assert index["A00006"].edit_ready is True
    assert index["A00007"].edit_ready is False
    assert Shot(base_code="A00006", folder=Path("/x"),
                notion=index["A00006"]).ready_for_edit is True
