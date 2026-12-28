"""Unit tests for rough-cut resolution in the Premiere launcher."""

from __future__ import annotations

from pathlib import Path

from lizards_automation.adobe import premiere
from lizards_automation.project_profile import DEFAULT_PROFILE as LIZ


def _make_edit_folder(root: Path) -> Path:
    """Create an edit folder with several rough-cut and decoy projects."""
    edit = root / "02_EDIT"
    edit.mkdir()
    for name in (
        "LIZARDS_Rough cut_V03.prproj",
        "LIZARDS_Rough cut_V04.prproj",
        "LIZARDS_Rough cut_V04_1.prproj",
        "LIZARDS_Rough cut_V05.prproj",
        "LIZARDS_CONTENT_V09.prproj",  # higher V, but not a rough cut
        "LIZARDS_Rough cut_notes.txt",  # wrong suffix
    ):
        (edit / name).write_text("x")
    return edit


def test_picks_highest_version_rough_cut(tmp_path: Path) -> None:
    """The highest-version rough cut wins; decoys/suffixes are ignored."""
    edit = _make_edit_folder(tmp_path)
    found = premiere.find_rough_cut(edit, LIZ)
    assert found is not None
    assert found.name == "LIZARDS_Rough cut_V05.prproj"
    assert "LIZARDS_Rough cut_V05.prproj" in premiere.describe_open(found, edit)


def test_no_rough_cut_returns_none(tmp_path: Path) -> None:
    """A folder with only a non-rough-cut project yields None."""
    other = tmp_path / "empty_edit"
    other.mkdir()
    (other / "LIZARDS_CONTENT_V01.prproj").write_text("x")
    assert premiere.find_rough_cut(other, LIZ) is None
    assert premiere.describe_open(None, other).startswith("no rough-cut")


def test_missing_folder_returns_none(tmp_path: Path) -> None:
    """A missing edit folder yields None rather than raising."""
    assert premiere.find_rough_cut(tmp_path / "nope", LIZ) is None
