"""Unit tests for the Premiere edit-import orchestration and bridge (#11).

Covers the step-3 slice: importing a rendered edit MP4 into the rough-cut
Premiere project's footage bin. The actual Premiere scripting call is
monkeypatched -- as in the AE render tests, nothing here launches Premiere.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from lizards_automation import edit_pipeline
from lizards_automation.adobe import premiere_edit
from lizards_automation.project_profile import DEFAULT_PROFILE as LIZ


def _edit_folder(root: Path, *, with_rough_cut: bool = True) -> Path:
    """Build an edit folder, optionally with versioned rough-cut projects."""
    edit = root / "02_EDIT"
    edit.mkdir(parents=True, exist_ok=True)
    if with_rough_cut:
        (edit / "LIZARDS_rough cut_v001.prproj").write_text("x")
        (edit / "LIZARDS_rough cut_v002.prproj").write_text("x")
        (edit / "unrelated_v009.prproj").write_text("x")  # no hint -> ignored
    return edit


# ---- build_import_script --------------------------------------------------
def test_build_import_script_embeds_values() -> None:
    """The generated .jsx carries the project, bin, MP4 and result paths."""
    script = premiere_edit.build_import_script(
        prproj=Path("/p/02_EDIT/rough cut_v002.prproj"),
        footage_bin="01_FOOTAGE",
        mp4=Path("/p/SH_A00006/Exports/SH_A00006_V01.mp4"),
        result_file=Path("/tmp/r.txt"),
    )
    assert "rough cut_v002.prproj" in script
    assert '"01_FOOTAGE"' in script
    assert "SH_A00006_V01.mp4" in script
    assert "importFiles" in script
    assert "createBin" in script  # creates the bin when missing
    assert "SKIP_EXISTS" in script  # idempotency branch is present


def test_describe_import_is_human_readable() -> None:
    """The dry-run description names the clip, bin and project."""
    text = premiere_edit.describe_import(
        Path("/p/rough cut_v002.prproj"),
        "01_FOOTAGE",
        Path("/p/SH_A00006_V01.mp4"),
    )
    assert "SH_A00006_V01.mp4" in text
    assert "01_FOOTAGE" in text
    assert "rough cut_v002.prproj" in text


# ---- run_edit_import ------------------------------------------------------
def _block_premiere(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make any real Premiere import call fail the test if reached."""
    def _boom(*a: object, **k: object) -> str:
        raise AssertionError("import_mp4_to_premiere must not run in dry-run")
    monkeypatch.setattr(premiere_edit, "import_mp4_to_premiere", _boom)


def test_run_edit_import_dry_run_plans_without_scripting(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Dry-run resolves the rough cut and plans the import but runs nothing."""
    _block_premiere(monkeypatch)
    edit = _edit_folder(tmp_path)
    mp4 = tmp_path / "SH_A00006" / "Exports" / "SH_A00006_V01.mp4"
    mp4.parent.mkdir(parents=True)
    mp4.write_bytes(b"\x00")
    logs: list = []
    res = edit_pipeline.run_edit_import(mp4, edit, dry_run=True, log=logs.append)
    assert res.success and res.error is None
    assert res.prproj is not None and res.prproj.name == "LIZARDS_rough cut_v002.prproj"
    assert not res.warnings  # MP4 present => no missing-file warning
    assert any("DRY RUN" in line for line in logs)


def test_run_edit_import_errors_without_rough_cut(tmp_path: Path) -> None:
    """No rough-cut .prproj in the edit folder yields a clear error."""
    edit = _edit_folder(tmp_path, with_rough_cut=False)
    mp4 = tmp_path / "SH_A00006_V01.mp4"
    mp4.write_bytes(b"\x00")
    res = edit_pipeline.run_edit_import(mp4, edit, dry_run=True)
    assert not res.success and res.error is not None
    assert "no rough-cut" in res.error.lower()


def test_run_edit_import_warns_when_mp4_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A planned import of a not-yet-rendered MP4 warns but still resolves."""
    _block_premiere(monkeypatch)
    edit = _edit_folder(tmp_path)
    mp4 = tmp_path / "SH_A00006" / "Exports" / "SH_A00006_V01.mp4"  # not created
    res = edit_pipeline.run_edit_import(mp4, edit, dry_run=True, log=lambda _m: None)
    assert res.success  # planning still succeeds
    assert any("not found" in w for w in res.warnings)


def test_run_edit_import_live_calls_bridge(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With dry_run off, the Premiere import bridge is invoked once."""
    edit = _edit_folder(tmp_path)
    mp4 = tmp_path / "SH_A00006" / "Exports" / "SH_A00006_V01.mp4"
    mp4.parent.mkdir(parents=True)
    mp4.write_bytes(b"\x00")

    calls: list = []

    def _fake_import(prproj: Path, bin_name: str, clip: Path, profile: object) -> str:
        calls.append((prproj, bin_name, clip))
        return "BIN:01_FOOTAGE\nIMPORTED:" + str(clip)

    monkeypatch.setattr(premiere_edit, "import_mp4_to_premiere", _fake_import)
    res = edit_pipeline.run_edit_import(mp4, edit, dry_run=False, log=lambda _m: None)
    assert res.success and res.error is None
    assert len(calls) == 1
    assert calls[0][1] == LIZ.premiere_footage_bin
    assert calls[0][0].name == "LIZARDS_rough cut_v002.prproj"
