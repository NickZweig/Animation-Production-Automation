"""Shared pytest fixtures.

Everything runs in a pytest ``tmp_path`` -- no Notion, no Adobe, no real
project files are touched.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from animprod_core.profiles import DEFAULT_PROFILE as PROFILE


def build_sample_project(root: Path) -> None:
    """Create a small, deterministic project tree under ``root``.

    Mirrors the layout the scan/rule code expects: two shots, one with a
    misfiled ``.aep``, a loose export, a frame, and a sub-shot ``.tvpp``; the
    other with a legacy-named file, a wrong-shot export, ignore-noise, and a
    missing ``Renders`` folder.

    Parameters
    ----------
    root : Path
        Directory to populate (typically a pytest ``tmp_path``).
    """
    shots = root / "01_ANIMATION" / "LIZARDS_SHOTS"
    for code in ("A00001", "A00002"):
        for folder in PROFILE.shot_folders:
            (shots / f"SH_{code}" / folder).mkdir(parents=True, exist_ok=True)
    shot1 = shots / "SH_A00001"
    (shot1 / "Misc" / "LIZARDS_SH_A00001_V01.aep").write_text("aep")
    (shot1 / "2_Rough Animation" / "LIZARDS_A00001A_V02.tvpp").write_text("tvpp")
    (shot1 / "LIZARDS_SH_A00001_V01.mp4").write_text("mp4")
    (shot1 / "4_Color Animation" / "SH_A00001_001.tif").write_text("tif")
    shot2 = shots / "SH_A00002"
    (shot2 / "Exports" / "LIZARDS_SH_A00001_V09.mp4").write_text("mp4")
    (shot2 / "2_Rough Animation" / "LIZARDS_SH00002_V01.tvpp").write_text("tvpp")
    (shot2 / ".DS_Store").write_text("noise")
    (shot2 / "1_Layout" / "LIZARDS_SH_A00002_V01_tvpp_backup").mkdir()
    shutil.rmtree(shot2 / "Renders")


@pytest.fixture
def project_root(tmp_path: Path) -> Path:
    """A populated sample project tree, returned as its root path."""
    build_sample_project(tmp_path)
    return tmp_path
