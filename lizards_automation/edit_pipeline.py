"""Per-shot edit-export orchestration (issue #11).

A process *separate* from the comp pipeline: it takes a shot already marked
*ready for edit* in Notion, resolves its highest-version composited ``.aep``
and the main comp inside the project's configured folder, and renders a
versioned MP4 into the shot's Exports folder for import into the edit.

Mirrors ``pipeline.py``'s safety model: idempotent versioned output, dry-run by
default (logs the plan, runs no Adobe scripting), and a plain result object.

Importing the rendered MP4 into the rough-cut Premiere project's footage bin is
:func:`run_edit_import`; placing the imported clips onto a duplicated sequence
at their shot-code markers is :func:`run_edit_place`. Together these cover
issue #11's steps 1-4 (the render, the import, and the timeline placement).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, List, Optional, Tuple

from .adobe import edit_export, premiere, premiere_edit
from .models import Shot
from .project_profile import DEFAULT_PROFILE, ProjectProfile
from .versioning import highest_version, next_version

LogFn = Callable[[str], None]


@dataclass
class EditExportResult:
    """Outcome of rendering one shot's edit MP4: the artefact and any errors."""

    shot: str
    skipped: bool = False
    success: bool = False
    aep: Optional[Path] = None
    mp4: Optional[Path] = None
    warnings: List[str] = field(default_factory=list)
    error: Optional[str] = None


@dataclass
class EditImportResult:
    """Outcome of importing one edit MP4 into the Premiere rough-cut project."""

    mp4: str
    success: bool = False
    prproj: Optional[Path] = None
    warnings: List[str] = field(default_factory=list)
    error: Optional[str] = None


@dataclass
class EditPlaceResult:
    """Outcome of placing imported clips onto a duplicated Premiere sequence."""

    count: int
    success: bool = False
    prproj: Optional[Path] = None
    warnings: List[str] = field(default_factory=list)
    error: Optional[str] = None


def resolve_main_aep(shot: Shot, profile: ProjectProfile = DEFAULT_PROFILE) -> Optional[Path]:
    """Return the highest-version ``.aep`` in the shot's composite folder.

    Parameters
    ----------
    shot : Shot
        The shot whose composited project is sought.
    profile : ProjectProfile, optional
        Supplies the composite subfolder name and version pattern.

    Returns
    -------
    Path or None
        The highest-version ``.aep``, or ``None`` if the folder has none.
    """
    comp_dir = shot.folder / profile.composite_subfolder
    if not comp_dir.is_dir():
        return None
    aeps = [p for p in comp_dir.iterdir() if p.is_file() and p.suffix.lower() == ".aep"]
    return highest_version(aeps, profile.edit_mp4_version_regex)


def next_export_path(shot: Shot, profile: ProjectProfile = DEFAULT_PROFILE) -> Path:
    """Return the next free versioned MP4 path in the shot's Exports folder.

    Parameters
    ----------
    shot : Shot
        The shot being exported.
    profile : ProjectProfile, optional
        Supplies the Exports subfolder, filename template and version pattern.

    Returns
    -------
    Path
        ``<shot>/Exports/SH_<code>_V##.mp4`` with the next free version.
    """
    exports_dir = shot.folder / profile.exports_subfolder
    existing = list(exports_dir.iterdir()) if exports_dir.is_dir() else []
    mp4s = [p for p in existing if p.suffix.lower() == ".mp4"]
    version = next_version(mp4s, profile.edit_mp4_version_regex, start=1)
    name = profile.edit_mp4_template.format(code=shot.base_code, version=version)
    return exports_dir / name


def run_edit_export(
    shot: Shot,
    dry_run: bool = True,
    profile: ProjectProfile = DEFAULT_PROFILE,
    log: LogFn = print,
    *,
    require_ready: bool = True,
) -> EditExportResult:
    """Render one ready-for-edit shot's main comp to a versioned MP4.

    Dry-run by default: with ``dry_run=True`` it only logs the plan and runs no
    After Effects scripting. Only the render step is performed; importing into
    Premiere is not part of this process yet (see module docstring).

    Parameters
    ----------
    shot : Shot
        The shot to export.
    dry_run : bool, optional
        Log the plan without running After Effects.
    profile : ProjectProfile, optional
        The project profile to use.
    log : callable, optional
        Receives progress lines.
    require_ready : bool, optional
        When true (default), a shot not flagged *ready for edit* in Notion is
        skipped with a warning rather than rendered.

    Returns
    -------
    EditExportResult
        The rendered MP4 (or planned path) plus any warnings or error.
    """
    result = EditExportResult(shot=shot.display_name)
    tag = "[DRY RUN] " if dry_run else ""
    log(f"{tag}=== edit export: {shot.display_name} ({shot.base_code}) ===")

    if require_ready and not shot.ready_for_edit:
        msg = (
            f"not flagged {profile.notion.edit_ready_status_prop}="
            f"{profile.notion.edit_ready_value} in Notion"
        )
        result.warnings.append(f"Shot {msg} — skipped.")
        log(f"  SKIP: {msg}.")
        result.skipped = True
        return result

    aep = resolve_main_aep(shot, profile)
    if aep is None:
        result.error = (
            f"No .aep found in {profile.composite_subfolder} — comp the shot first."
        )
        log(f"  ERROR: {result.error}")
        return result
    result.aep = aep

    out_mp4 = next_export_path(shot, profile)
    result.mp4 = out_mp4
    log(f"  {tag}{edit_export.describe(aep, profile.ae_main_comp_folder, out_mp4)}")

    if not dry_run:
        out_mp4.parent.mkdir(parents=True, exist_ok=True)
        try:
            out = edit_export.render_comp_to_mp4(
                aep, profile.ae_main_comp_folder, shot.base_code, out_mp4, profile
            )
            log("    After Effects:\n    " + out.replace("\n", "\n    "))
        except Exception as e:  # surfaced, not swallowed
            result.error = f"AE render failed: {e}"
            log(f"  ERROR: {result.error}")
            return result
        if not out_mp4.exists():
            result.warnings.append("Render reported done but no MP4 was found.")
            log("  WARN: render finished but the MP4 is missing — check AE/output module.")

    result.success = True
    log(f"  {tag}DONE.")
    return result


def run_edit_import(
    mp4: Path,
    edit_folder: Path,
    dry_run: bool = True,
    profile: ProjectProfile = DEFAULT_PROFILE,
    log: LogFn = print,
) -> EditImportResult:
    """Import a rendered edit MP4 into the rough-cut project's footage bin.

    Finds the highest-version rough-cut ``.prproj`` in ``edit_folder`` (the same
    project the *Open rough cut* action launches) and imports ``mp4`` into the
    profile's footage bin. Dry-run by default: with ``dry_run=True`` it only
    logs the plan and runs no Premiere scripting. The import itself is
    idempotent -- a clip already in the bin with the same path is skipped.

    Parameters
    ----------
    mp4 : Path
        The rendered edit MP4 to import (e.g. from :func:`run_edit_export`).
    edit_folder : Path
        The configured edit folder holding the rough-cut project.
    dry_run : bool, optional
        Log the plan without running Premiere.
    profile : ProjectProfile, optional
        The project profile to use.
    log : callable, optional
        Receives progress lines.

    Returns
    -------
    EditImportResult
        The targeted rough-cut project plus any warnings or error.
    """
    result = EditImportResult(mp4=mp4.name)
    tag = "[DRY RUN] " if dry_run else ""
    log(f"{tag}=== edit import: {mp4.name} ===")

    rough_cut = premiere.find_rough_cut(edit_folder, profile)
    if rough_cut is None:
        result.error = premiere.describe_open(None, edit_folder)
        log(f"  ERROR: {result.error}")
        return result
    result.prproj = rough_cut

    if not mp4.exists():
        result.warnings.append(f"MP4 not found: {mp4} — render it first.")
        log(f"  WARN: {result.warnings[-1]}")

    log(
        f"  {tag}"
        + premiere_edit.describe_import(rough_cut, profile.premiere_footage_bin, mp4)
    )

    if not dry_run:
        try:
            out = premiere_edit.import_mp4_to_premiere(
                rough_cut, profile.premiere_footage_bin, mp4, profile
            )
            log("    Premiere:\n    " + out.replace("\n", "\n    "))
        except Exception as e:  # surfaced, not swallowed
            result.error = f"Premiere import failed: {e}"
            log(f"  ERROR: {result.error}")
            return result

    result.success = True
    log(f"  {tag}DONE.")
    return result


def run_edit_place(
    placements: List[Tuple[str, Path]],
    edit_folder: Path,
    dry_run: bool = True,
    profile: ProjectProfile = DEFAULT_PROFILE,
    log: LogFn = print,
) -> EditPlaceResult:
    """Place imported clips onto a duplicated sequence at their shot markers.

    Duplicates the rough cut's top/reference sequence into a new versioned
    sequence and overwrites each clip onto the configured video track at the
    sequence marker whose name equals the shot code. Building a fresh sequence
    each run means re-runs never clash with a previous placement. Dry-run by
    default: with ``dry_run=True`` it only logs the plan and runs no Premiere
    scripting.

    Parameters
    ----------
    placements : list of (str, Path)
        ``(shot_code, mp4_path)`` pairs to place; the MP4s are expected to be
        imported already (see :func:`run_edit_import`).
    edit_folder : Path
        The configured edit folder holding the rough-cut project.
    dry_run : bool, optional
        Log the plan without running Premiere.
    profile : ProjectProfile, optional
        The project profile to use.
    log : callable, optional
        Receives progress lines.

    Returns
    -------
    EditPlaceResult
        The targeted rough-cut project plus any warnings or error.
    """
    result = EditPlaceResult(count=len(placements))
    tag = "[DRY RUN] " if dry_run else ""
    log(f"{tag}=== edit placement: {len(placements)} shot(s) ===")

    if not placements:
        result.warnings.append("No shots to place.")
        log("  WARN: nothing to place.")
        result.success = True
        return result

    rough_cut = premiere.find_rough_cut(edit_folder, profile)
    if rough_cut is None:
        result.error = premiere.describe_open(None, edit_folder)
        log(f"  ERROR: {result.error}")
        return result
    result.prproj = rough_cut

    log(
        f"  {tag}"
        + premiere_edit.describe_place(
            rough_cut,
            profile.premiere_edit_sequence_suffix,
            profile.premiere_edit_track_index,
            placements,
        )
    )

    if not dry_run:
        try:
            out = premiere_edit.place_shots_in_sequence(rough_cut, placements, profile)
            log("    Premiere:\n    " + out.replace("\n", "\n    "))
        except Exception as e:  # surfaced, not swallowed
            result.error = f"Premiere placement failed: {e}"
            log(f"  ERROR: {result.error}")
            return result

    result.success = True
    log(f"  {tag}DONE.")
    return result
