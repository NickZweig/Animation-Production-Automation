"""TVPaint support.

TVPaint has no AppleScript dictionary and its George scripting is driven from
inside the app, so this bridge stays at the file level -- which covers what
production actually needs from automation: start a shot from a template
project, and cut a new version of an existing one. Both are plain, reversible
file operations.
"""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import List, Optional

from ..naming import build_name, highest_version_file, parse_name

TVPAINT_EXT = ".tvpp"
BACKUP_SUFFIX = "_tvpp_backup"


def project_files(folder: Path) -> List[Path]:
    """Every ``.tvpp`` in a folder, ignoring TVPaint's own backup folders."""
    if not folder.is_dir():
        return []
    return sorted(
        p for p in folder.iterdir()
        if p.suffix.lower() == TVPAINT_EXT and BACKUP_SUFFIX not in p.name
    )


def latest_project(folder: Path, project_token: Optional[str] = None) -> Optional[Path]:
    """Highest-version ``.tvpp`` in *folder*, or ``None`` if there are none."""
    return highest_version_file(project_files(folder), project_token)


def next_version_path(
    folder: Path, project_token: str, shot_code: str, tag: str = "", initials: str = ""
) -> Path:
    """Path for the next version in ``folder`` (V01 when the folder is empty)."""
    existing = project_files(folder)
    highest = 0
    for path in existing:
        parsed = parse_name(path.name, project_token)
        if parsed.version:
            highest = max(highest, parsed.version)
    return folder / build_name(
        project_token, shot_code, highest + 1, TVPAINT_EXT, tag=tag, initials=initials
    )


def copy_project(source: Path, dest: Path) -> Path:
    """Copy a ``.tvpp`` (never overwriting) and return the new path."""
    if not source.is_file():
        raise FileNotFoundError(f"No TVPaint project at {source}")
    if dest.exists():
        raise FileExistsError(f"Already exists: {dest}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(str(source), str(dest))
    return dest
