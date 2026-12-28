"""Launch Adobe Premiere Pro for a shot.

Unlike Photoshop and After Effects, Premiere is not scripted through
ExtendScript here -- there is no assembly step. This module simply brings
Premiere up and hands it the shot's rendered exports so an editor can start
cutting. The application name is resolved version-agnostically, so whatever
Premiere release is installed gets used.
"""

from __future__ import annotations

from pathlib import Path
from typing import List

from animprod_core.dcc.apps import open_in_app, resolve_app_name

from ..models import Shot
from ..project_profile import ProjectProfile

# Rendered deliverables an editor would want handed to Premiere.
EXPORT_SUFFIXES = {".mp4", ".mov"}


def collect_exports(shot: Shot, profile: ProjectProfile) -> List[Path]:
    """Return the shot's rendered exports, sorted by name.

    Looks only in the shot's ``Exports`` subfolder (``profile.exports_subfolder``)
    for files whose suffix is in :data:`EXPORT_SUFFIXES`. A missing folder
    yields an empty list rather than raising.

    Parameters
    ----------
    shot : Shot
        The shot whose exports to gather.
    profile : ProjectProfile
        Active project profile (provides the exports subfolder name).

    Returns
    -------
    list of Path
        Matching export files, sorted; empty when none are present.
    """
    exports_dir = shot.folder / profile.exports_subfolder
    if not exports_dir.is_dir():
        return []
    return sorted(
        p
        for p in exports_dir.iterdir()
        if p.is_file() and p.suffix.lower() in EXPORT_SUFFIXES
    )


def describe_open(shot: Shot, exports: List[Path]) -> str:
    """Human-readable summary of what opening the shot in Premiere will do.

    Parameters
    ----------
    shot : Shot
        The shot being opened.
    exports : list of Path
        The exports that will be handed to Premiere (may be empty).

    Returns
    -------
    str
        A log-friendly description.
    """
    if exports:
        return (
            f"open {shot.display_name} in Premiere: "
            f"{len(exports)} export(s) -> {', '.join(p.name for p in exports)}"
        )
    return f"launch Premiere (no exports found for {shot.display_name})"


def open_shot_in_premiere(shot: Shot, profile: ProjectProfile) -> str:
    """Launch Premiere, importing the shot's exports when there are any.

    Parameters
    ----------
    shot : Shot
        The shot to open.
    profile : ProjectProfile
        Active project profile (provides the exports subfolder and the
        preferred Premiere application name).

    Returns
    -------
    str
        The launch command's human-readable result.

    Raises
    ------
    RuntimeError
        If the ``open`` command fails (for example Premiere is not installed).
    """
    exports = collect_exports(shot, profile)
    app_name = resolve_app_name(profile.premiere_app_name, "premiere")
    return open_in_app(app_name, *exports)
