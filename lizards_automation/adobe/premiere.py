"""Open the project's rough-cut edit in Adobe Premiere Pro.

Premiere is not scripted like Photoshop / After Effects -- there is no
ExtendScript step. The edit lives at the project level (not per shot): a
single rough-cut Premiere project in the configured *edit folder* (for Lizards
this is ``02_EDIT``, a sibling of the shots folder). This module finds the
highest-version rough-cut ``.prproj`` there and launches Premiere on it. The
application name is resolved version-agnostically, so whatever Premiere release
is installed gets used.
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from animprod_core.dcc.apps import open_in_app, resolve_app_name

from ..project_profile import ProjectProfile
from ..versioning import highest_version

# A rough-cut project is identified by this phrase appearing in its file name
# (case-insensitive), so unrelated .prproj files in the same folder are ignored.
ROUGH_CUT_HINT = "rough cut"


def find_rough_cut(edit_folder: Path, profile: ProjectProfile) -> Optional[Path]:
    """Return the highest-version rough-cut ``.prproj`` in ``edit_folder``.

    Only ``.prproj`` files whose name contains :data:`ROUGH_CUT_HINT`
    (case-insensitive) are considered; among those the highest version wins
    (using ``profile.exports_version_regex``). A missing folder or no match
    yields ``None`` rather than raising.

    Parameters
    ----------
    edit_folder : Path
        The configured edit folder (e.g. ``02_EDIT``).
    profile : ProjectProfile
        Active project profile (provides the version-matching pattern).

    Returns
    -------
    Path or None
        The chosen rough-cut project, or ``None`` when none is found.
    """
    if not edit_folder.is_dir():
        return None
    candidates = [
        p
        for p in edit_folder.iterdir()
        if p.is_file()
        and p.suffix.lower() == ".prproj"
        and ROUGH_CUT_HINT in p.name.lower()
    ]
    if not candidates:
        return None
    return highest_version(candidates, profile.exports_version_regex)


def describe_open(rough_cut: Optional[Path], edit_folder: Path) -> str:
    """Human-readable summary of what opening the rough cut will do.

    Parameters
    ----------
    rough_cut : Path or None
        The resolved rough-cut project, or ``None`` when none was found.
    edit_folder : Path
        The edit folder that was searched.

    Returns
    -------
    str
        A log-friendly description.
    """
    if rough_cut is not None:
        return f"open rough cut in Premiere: {rough_cut.name}"
    return f"no rough-cut .prproj found in {edit_folder}"


def open_rough_cut(edit_folder: Path, profile: ProjectProfile) -> str:
    """Launch Premiere on the project's highest-version rough-cut edit.

    Parameters
    ----------
    edit_folder : Path
        The configured edit folder to search.
    profile : ProjectProfile
        Active project profile (version pattern + preferred Premiere name).

    Returns
    -------
    str
        The launch command's human-readable result.

    Raises
    ------
    FileNotFoundError
        When no rough-cut ``.prproj`` is found in ``edit_folder``.
    RuntimeError
        When the ``open`` command itself fails.
    """
    rough_cut = find_rough_cut(edit_folder, profile)
    if rough_cut is None:
        raise FileNotFoundError(describe_open(None, edit_folder))
    app_name = resolve_app_name(profile.premiere_app_name, "premiere")
    return open_in_app(app_name, rough_cut)
