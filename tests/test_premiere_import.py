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


# ---- build_place_script ---------------------------------------------------
def test_build_place_script_embeds_placement_logic() -> None:
    """The placement .jsx carries the markers, track, suffix and overwrite call."""
    script = premiere_edit.build_place_script(
        prproj=Path("/p/rough cut_v002.prproj"),
        footage_bin="01_FOOTAGE",
        sequence_suffix="EDIT",
        track_index=0,
        placements=[("A00006", Path("/p/SH_A00006_V01.mp4")),
                    ("A00007", Path("/p/SH_A00007_V02.mp4"))],
        result_file=Path("/tmp/r.txt"),
    )
    assert '"A00006"' in script and '"A00007"' in script
    assert "SH_A00006_V01.mp4" in script
    assert '"EDIT"' in script
    assert "overwriteClip" in script  # documented placement call
    assert "videoTracks[TRACK_INDEX]" in script
    assert "m.name === code" in script  # marker matched by shot code


def test_build_place_script_track_index_is_numeric() -> None:
    """The track index is embedded as a bare number, not a string literal."""
    script = premiere_edit.build_place_script(
        prproj=Path("/p/x.prproj"),
        footage_bin="01_FOOTAGE",
        sequence_suffix="EDIT",
        track_index=2,
        placements=[("A00006", Path("/p/a.mp4"))],
        result_file=Path("/tmp/r.txt"),
    )
    assert "var TRACK_INDEX = 2;" in script


def test_describe_place_names_track_and_codes() -> None:
    """The dry-run description reports V-track (1-based) and the shot codes."""
    text = premiere_edit.describe_place(
        Path("/p/rough cut_v002.prproj"),
        "EDIT",
        0,
        [("A00006", Path("/p/a.mp4")), ("A00007", Path("/p/b.mp4"))],
    )
    assert "V1" in text  # track_index 0 -> V1
    assert "A00006" in text and "A00007" in text
    assert "2 clip(s)" in text


# ---- run_edit_place -------------------------------------------------------
def _block_place(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make any real Premiere placement call fail the test if reached."""
    def _boom(*a: object, **k: object) -> str:
        raise AssertionError("place_shots_in_sequence must not run in dry-run")
    monkeypatch.setattr(premiere_edit, "place_shots_in_sequence", _boom)


def test_run_edit_place_dry_run_plans_without_scripting(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Dry-run resolves the rough cut and plans placement but runs nothing."""
    _block_place(monkeypatch)
    edit = _edit_folder(tmp_path)
    placements = [("A00006", tmp_path / "SH_A00006_V01.mp4")]
    logs: list = []
    res = edit_pipeline.run_edit_place(placements, edit, dry_run=True, log=logs.append)
    assert res.success and res.error is None and res.count == 1
    assert res.prproj is not None and res.prproj.name == "LIZARDS_rough cut_v002.prproj"
    assert any("DRY RUN" in line for line in logs)


# ---- host probe (smoke test, #11 verification) ----------------------------
def test_build_probe_script_without_project() -> None:
    """Without a project the probe reports version + handshake only."""
    script = premiere_edit.build_probe_script(Path("/tmp/r.txt"))
    assert "app.version" in script
    assert "HANDSHAKE:ok" in script
    assert 'var DO_PROJECT = "0";' in script  # project branch disabled


def test_build_probe_script_with_project_probes_duplication() -> None:
    """With a project the probe opens it and probes sequence duplication."""
    script = premiere_edit.build_probe_script(
        Path("/tmp/r.txt"), Path("/p/LIZARDS_rough cut_v002.prproj")
    )
    assert 'var DO_PROJECT = "1";' in script
    assert "rough cut_v002.prproj" in script
    assert "clone" in script       # primary duplication probe
    assert "enableQE" in script    # QE-DOM fallback
    assert "DUPMETHOD" in script


def test_probe_premiere_host_reads_result(monkeypatch: pytest.MonkeyPatch) -> None:
    """The host probe runs the bridge and returns the written report."""
    def _fake_run(path: Path, app_name: str, timeout: int = 600) -> str:
        result_file = premiere_edit.es.SCRIPT_DIR / "prprobe.result.txt"
        result_file.write_text("VERSION:25.0\nHANDSHAKE:ok", encoding="utf-8")
        return "ok"

    # Pretend the pinned Premiere is installed so resolution succeeds without
    # depending on what is installed on the test machine.
    bundle = Path("/Applications/Adobe Premiere Pro 2026/Adobe Premiere Pro 2026.app")
    monkeypatch.setattr(premiere_edit, "find_app", lambda *_: bundle)
    monkeypatch.setattr(premiere_edit.es, "run_premiere", _fake_run)
    out = premiere_edit.probe_premiere_host(LIZ)
    assert "HANDSHAKE:ok" in out and "VERSION:25.0" in out


def test_run_edit_place_empty_is_noop(tmp_path: Path) -> None:
    """No placements succeeds as a no-op with a warning and no rough-cut lookup."""
    edit = _edit_folder(tmp_path, with_rough_cut=False)  # would error if looked up
    res = edit_pipeline.run_edit_place([], edit, dry_run=True)
    assert res.success and res.prproj is None
    assert any("nothing" in w.lower() or "no shots" in w.lower() for w in res.warnings)


def test_run_edit_place_errors_without_rough_cut(tmp_path: Path) -> None:
    """A non-empty placement with no rough-cut project yields a clear error."""
    edit = _edit_folder(tmp_path, with_rough_cut=False)
    res = edit_pipeline.run_edit_place(
        [("A00006", tmp_path / "a.mp4")], edit, dry_run=True
    )
    assert not res.success and res.error is not None
    assert "no rough-cut" in res.error.lower()


def test_run_edit_place_live_calls_bridge(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With dry_run off, the placement bridge is invoked with the pairs."""
    edit = _edit_folder(tmp_path)
    placements = [("A00006", tmp_path / "a.mp4"), ("A00007", tmp_path / "b.mp4")]

    calls: list = []

    def _fake_place(prproj: Path, pairs: list, profile: object) -> str:
        calls.append((prproj, pairs))
        return "NEWSEQ:rough cut EDIT v01\nPLACED:A00006@1.0\nPLACED:A00007@5.0"

    monkeypatch.setattr(premiere_edit, "place_shots_in_sequence", _fake_place)
    res = edit_pipeline.run_edit_place(placements, edit, dry_run=False, log=lambda _m: None)
    assert res.success and res.error is None
    assert len(calls) == 1
    assert calls[0][0].name == "LIZARDS_rough cut_v002.prproj"
    assert [c for c, _ in calls[0][1]] == ["A00006", "A00007"]


# ---- Premiere app resolution + bridge error legibility (#62) ---------------
def test_resolve_premiere_app_returns_installed_stem(monkeypatch) -> None:
    """When the pinned Premiere is installed, its bundle stem is returned."""
    bundle = Path("/Applications/Adobe Premiere Pro 2026/Adobe Premiere Pro 2026.app")
    monkeypatch.setattr(premiere_edit, "find_app", lambda *_: bundle)
    assert premiere_edit._resolve_premiere_app(LIZ) == "Adobe Premiere Pro 2026"


def test_resolve_premiere_app_raises_when_not_installed(monkeypatch) -> None:
    """A missing pinned Premiere raises a clear error citing #62, not a fallback."""
    monkeypatch.setattr(premiere_edit, "find_app", lambda *_: None)
    with pytest.raises(premiere_edit.es.AdobeScriptError) as excinfo:
        premiere_edit._resolve_premiere_app(LIZ)
    msg = str(excinfo.value)
    assert "not installed" in msg
    assert "#62" in msg


def test_run_premiere_wraps_terminology_error(monkeypatch) -> None:
    """A -2741 AppleScript terminology error is re-raised with #62 guidance."""
    from animprod_core.dcc import extendscript as es

    monkeypatch.setattr(es.subprocess, "run", lambda *a, **k: None)

    def _boom(_script: str, _timeout: int) -> str:
        raise es.AdobeScriptError('73:74: syntax error: ... found """. (-2741)')

    monkeypatch.setattr(es, "_run_osascript", _boom)
    with pytest.raises(es.AdobeScriptError) as excinfo:
        es.run_premiere(Path("/tmp/x.jsx"), "Adobe Premiere Pro 2027")
    msg = str(excinfo.value)
    assert "DoScriptFile" in msg
    assert "#62" in msg
