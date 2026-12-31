"""Unit tests for the edit-export orchestration and AE render bridge (#11)."""

from __future__ import annotations

from pathlib import Path

import pytest

from lizards_automation import edit_pipeline
from lizards_automation.adobe import edit_export, premiere, premiere_edit
from lizards_automation.models import NotionInfo, Shot
from lizards_automation.notion import NotionClient, NotionRow
from lizards_automation.project_profile import DEFAULT_PROFILE as LIZ


def _shot(root: Path, code: str = "A00006", *, ready: bool = True) -> Shot:
    """Build a shot folder on disk with a Notion snapshot."""
    folder = root / f"SH_{code}"
    folder.mkdir(parents=True, exist_ok=True)
    notion = NotionInfo(found=True, edit_ready=ready)
    return Shot(base_code=code, folder=folder, notion=notion)


def _ready_shot_with_comp(root: Path, code: str) -> Shot:
    """Build a ready-for-edit shot with a single composited ``.aep`` on disk."""
    shot = _shot(root, code, ready=True)
    comp = shot.folder / LIZ.composite_subfolder
    comp.mkdir()
    (comp / f"SH_{code}.aep").write_text("x")
    return shot


def _edit_folder(root: Path, *, with_rough_cut: bool = True) -> Path:
    """Build an edit folder, optionally with a versioned rough-cut project."""
    edit = root / "02_EDIT"
    edit.mkdir(parents=True, exist_ok=True)
    if with_rough_cut:
        (edit / "LIZARDS_rough cut_v001.prproj").write_text("x")
        (edit / "LIZARDS_rough cut_v002.prproj").write_text("x")
    return edit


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


# ---- codec selection (#72) ------------------------------------------------
def test_edit_codec_resolves_default_known_and_unknown() -> None:
    """edit_codec() returns the chosen spec, falling back to the default."""
    assert LIZ.edit_codec("prores422").filename_template.endswith(".mov")
    assert LIZ.edit_codec("h264").filename_template.endswith(".mp4")
    # None and an unknown id both fall back to the profile default (h264).
    assert LIZ.edit_codec(None).output_module == LIZ.edit_codec("h264").output_module
    assert LIZ.edit_codec("nope").output_module == LIZ.edit_codec("h264").output_module


def test_next_export_path_prores_uses_mov(tmp_path: Path) -> None:
    """A ProRes export is named with a .mov suffix."""
    shot = _shot(tmp_path)
    out = edit_pipeline.next_export_path(shot, LIZ, codec="prores422")
    assert out.name == "SH_A00006_V01.mov"


def test_next_export_path_versions_independent_per_codec(tmp_path: Path) -> None:
    """H.264 and ProRes keep separate version sequences (each scans its suffix)."""
    shot = _shot(tmp_path)
    exports = shot.folder / LIZ.exports_subfolder
    exports.mkdir()
    (exports / "SH_A00006_V01.mp4").write_text("x")
    (exports / "SH_A00006_V02.mp4").write_text("x")
    # ProRes ignores the .mp4 files and starts its own sequence at V01.
    prores = edit_pipeline.next_export_path(shot, LIZ, codec="prores422")
    assert prores.name == "SH_A00006_V01.mov"
    # H.264 continues past its own files.
    h264 = edit_pipeline.next_export_path(shot, LIZ, codec="h264")
    assert h264.name == "SH_A00006_V03.mp4"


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

    def _fake_render(
        aep: Path, folder: str, code: str, out: Path,
        profile: object, output_module: str,
    ) -> str:
        calls.append((aep, folder, code, out, output_module))
        out.write_bytes(b"\x00")  # simulate the rendered file appearing
        return "COMP:main\nRENDERED:" + str(out)

    monkeypatch.setattr(edit_export, "render_comp_to_mp4", _fake_render)
    res = edit_pipeline.run_edit_export(shot, dry_run=False, log=lambda _m: None)
    assert res.success and res.error is None
    assert len(calls) == 1 and calls[0][1] == LIZ.ae_main_comp_folder
    # The default codec's output module reaches the render bridge.
    assert calls[0][4] == LIZ.edit_codec(None).output_module
    assert res.mp4 is not None and res.mp4.exists()
    assert not res.warnings  # file present => no "missing MP4" warning


def test_run_edit_export_passes_codec_output_module_and_container(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A non-default codec's output module and .mov container reach the bridge."""
    shot = _shot(tmp_path)
    comp = shot.folder / LIZ.composite_subfolder
    comp.mkdir()
    (comp / "SH_A00006.aep").write_text("x")

    seen: dict = {}

    def _fake_render(
        aep: Path, folder: str, code: str, out: Path,
        profile: object, output_module: str,
    ) -> str:
        seen["out"] = out
        seen["om"] = output_module
        out.write_bytes(b"\x00")
        return "RENDERED"

    monkeypatch.setattr(edit_export, "render_comp_to_mp4", _fake_render)
    res = edit_pipeline.run_edit_export(
        shot, dry_run=False, log=lambda _m: None, codec="prores422"
    )
    assert res.success
    assert seen["out"].suffix == ".mov"
    assert seen["om"] == LIZ.edit_codec("prores422").output_module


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


# ---- run_edit_to_premiere (full flow: render -> import -> place) -----------
def _block_all_bridges(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fail the test if any AE/Premiere scripting bridge is actually invoked."""
    def _boom(*a: object, **k: object) -> str:
        raise AssertionError("no Adobe scripting may run in dry-run")
    monkeypatch.setattr(edit_export, "render_comp_to_mp4", _boom)
    monkeypatch.setattr(premiere_edit, "import_mp4_to_premiere", _boom)
    monkeypatch.setattr(premiere_edit, "place_shots_in_sequence", _boom)


def test_run_edit_to_premiere_dry_run_plans_all_steps(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Dry-run plans render, import and placement for every ready shot."""
    _block_all_bridges(monkeypatch)
    shots = [_ready_shot_with_comp(tmp_path, "A00006"),
             _ready_shot_with_comp(tmp_path, "A00007")]
    edit = _edit_folder(tmp_path)
    logs: list = []
    summary = edit_pipeline.run_edit_to_premiere(
        shots, edit, dry_run=True, log=logs.append
    )
    assert [r.success for r in summary.exports] == [True, True]
    assert len(summary.imports) == 2 and all(i.success for i in summary.imports)
    assert summary.placement is not None
    assert summary.placement.success and summary.placement.count == 2
    assert any("DRY RUN" in line for line in logs)


def test_run_edit_to_premiere_skips_premiere_without_edit_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With no edit folder, rendering still runs but Premiere steps are skipped."""
    _block_all_bridges(monkeypatch)
    shots = [_ready_shot_with_comp(tmp_path, "A00006")]
    logs: list = []
    summary = edit_pipeline.run_edit_to_premiere(
        shots, None, dry_run=True, log=logs.append
    )
    assert summary.exports and summary.exports[0].success
    assert summary.imports == [] and summary.placement is None
    assert any("no Edit folder" in line for line in logs)


def test_run_edit_to_premiere_excludes_unready_shots(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A not-ready shot is skipped and never reaches import or placement."""
    _block_all_bridges(monkeypatch)
    ready = _ready_shot_with_comp(tmp_path, "A00006")
    not_ready = _shot(tmp_path, "A00007", ready=False)
    edit = _edit_folder(tmp_path)
    summary = edit_pipeline.run_edit_to_premiere(
        [ready, not_ready], edit, dry_run=True, log=lambda _m: None
    )
    assert summary.exports[0].success and summary.exports[1].skipped
    assert len(summary.imports) == 1
    assert summary.placement is not None and summary.placement.count == 1


def test_run_edit_to_premiere_no_rendered_shots(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """When nothing renders there is no import and no placement."""
    _block_all_bridges(monkeypatch)
    edit = _edit_folder(tmp_path)
    summary = edit_pipeline.run_edit_to_premiere(
        [_shot(tmp_path, "A00007", ready=False)], edit, dry_run=True, log=lambda _m: None
    )
    assert summary.imports == [] and summary.placement is None


def test_run_edit_to_premiere_live_chains_all_bridges(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With dry_run off, each shot is rendered, imported and placed via the bridges."""
    shots = [_ready_shot_with_comp(tmp_path, "A00006"),
             _ready_shot_with_comp(tmp_path, "A00007")]
    edit = _edit_folder(tmp_path)
    calls = {"render": 0, "import": 0, "place": 0}

    def _fake_render(
        aep: Path, folder: str, code: str, out: Path,
        profile: object, output_module: str,
    ) -> str:
        calls["render"] += 1
        out.write_bytes(b"\x00")  # the rendered MP4 appears
        return "RENDERED"

    def _fake_import(prproj: Path, bin_name: str, mp4: Path, profile: object) -> str:
        calls["import"] += 1
        return "IMPORTED"

    def _fake_place(prproj: Path, placements: object, profile: object) -> str:
        calls["place"] += 1
        return "PLACED"

    monkeypatch.setattr(edit_export, "render_comp_to_mp4", _fake_render)
    monkeypatch.setattr(premiere_edit, "import_mp4_to_premiere", _fake_import)
    monkeypatch.setattr(premiere_edit, "place_shots_in_sequence", _fake_place)

    summary = edit_pipeline.run_edit_to_premiere(
        shots, edit, dry_run=False, log=lambda _m: None
    )
    assert calls == {"render": 2, "import": 2, "place": 1}
    assert all(r.success for r in summary.exports)
    assert all(i.success for i in summary.imports)
    assert summary.placement is not None and summary.placement.count == 2
    # The real rough cut was resolved, not a stub.
    assert summary.placement.prproj == premiere.find_rough_cut(edit, LIZ)
