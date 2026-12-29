"""Scan the filesystem for shots and cross-reference Notion.

Sources of truth: the filesystem (an existing .aep in 5_Composite => done)
and Notion (read-only, for status + BG). There is no internal database.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Dict, List, Optional

from .models import Asset, NotionInfo, Shot
from .project_profile import DEFAULT_PROFILE, ProjectProfile


def find_shots_root(project_path: Path, profile: ProjectProfile) -> Optional[Path]:
    """Return the directory that directly contains SH_* folders.

    Accepts either a project root (shots under ``shots_subpath``) or a folder
    that already contains the shot folders.
    """
    shot_re = re.compile(profile.shot_folder_regex)

    def has_shots(d: Path) -> bool:
        """Whether directory *d* contains any shot-named subfolders."""
        return d.is_dir() and any(
            shot_re.match(c.name) for c in d.iterdir() if c.is_dir()
        )

    if has_shots(project_path):
        return project_path
    candidate = project_path / profile.shots_subpath
    if has_shots(candidate):
        return candidate
    return None


def _collect_frames(asset_dir: Path, profile: ProjectProfile) -> List[Path]:
    """Return frames of the single highest-preference type present.

    Preference is TIFF > PNG > JPEG (see profile.frame_extension_priority). If a
    folder mixes types, only the winning tier is used; the rest are ignored.
    """
    files = [
        p for p in asset_dir.iterdir()
        if p.is_file() and not p.name.startswith(".")
    ]
    for tier in profile.frame_extension_priority:
        tier_exts = {e.lower() for e in tier}
        matched = [p for p in files if p.suffix.lower() in tier_exts]
        if matched:
            return sorted(matched, key=lambda p: p.name.lower())
    return []


def _scan_assets(shot_folder: Path, base_code: str, profile: ProjectProfile) -> List[Asset]:
    """Collect the roto source assets (and their frames) for one shot.

    Parameters
    ----------
    shot_folder : Path
        The shot's folder on disk.
    base_code : str
        The shot's base code.
    profile : ProjectProfile
        Supplies the roto source subfolder and code pattern.

    Returns
    -------
    list of Asset
        One asset per roto subfolder; empty if the roto root is missing.
    """
    roto_root = shot_folder / profile.roto_source_subfolder
    if not roto_root.is_dir():
        return []
    code_re = re.compile(profile.shot_code_regex)
    assets: List[Asset] = []
    for sub in sorted(roto_root.iterdir(), key=lambda p: p.name.lower()):
        if not sub.is_dir():
            continue
        m = code_re.match(sub.name)
        # Accept subfolders named with the full lettered code, or the bare
        # shot code (single-asset shots).
        code = sub.name if m else sub.name
        assets.append(
            Asset(code=code, folder=sub, frames=_collect_frames(sub, profile))
        )
    return assets


def _has_composite_aep(shot_folder: Path, profile: ProjectProfile) -> bool:
    """Whether the shot's composite subfolder already holds an ``.aep``."""
    comp = shot_folder / profile.composite_subfolder
    if not comp.is_dir():
        return False
    return any(p.suffix.lower() == ".aep" for p in comp.iterdir() if p.is_file())


def scan_project(
    project_path: Path,
    notion_index: Optional[Dict[str, NotionInfo]] = None,
    profile: ProjectProfile = DEFAULT_PROFILE,
) -> List[Shot]:
    """Discover all shots under ``project_path`` and attach Notion info."""
    notion_index = notion_index or {}
    shots_root = find_shots_root(project_path, profile)
    if shots_root is None:
        return []

    shot_re = re.compile(profile.shot_folder_regex)
    shots: List[Shot] = []
    for folder in sorted(shots_root.iterdir(), key=lambda p: p.name.lower()):
        m = shot_re.match(folder.name) if folder.is_dir() else None
        if not m:
            continue
        base_code = m.group("code").upper()
        shot = Shot(
            base_code=base_code,
            folder=folder,
            assets=_scan_assets(folder, base_code, profile),
            has_aep=_has_composite_aep(folder, profile),
            notion=notion_index.get(base_code, NotionInfo()),
        )
        shots.append(shot)
    return shots
