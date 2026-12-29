"""Resolve a Notion BG assignment to its source image on disk.

The shared BG library is organized as one subfolder per BG, named to match the
Notion ``BG`` value (e.g. ``02_BG/BG_08/LIZARDS_BG_08_01NZ.tif``). The
highest-version image in that folder is the BG source; a PSD copy is then saved
alongside it (see the pipeline) and that PSD is what gets imported into AE.

A lenient flat fallback is kept for any legacy files that still live directly in
the library root.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import List, Optional

from .project_profile import ProjectProfile
from .versioning import highest_version

_IMAGE_EXTS = {".tif", ".tiff", ".png", ".jpg", ".jpeg", ".exr"}


def bg_folder(bg_library: Path, bg_name: str) -> Optional[Path]:
    """Return the per-BG subfolder matching ``bg_name`` (case-insensitive)."""
    if not bg_name or not bg_library.is_dir():
        return None
    target = bg_name.strip().lower()
    for child in bg_library.iterdir():
        if child.is_dir() and child.name.strip().lower() == target:
            return child
    return None


def _images_in(folder: Path) -> List[Path]:
    """Return the image files directly inside *folder*."""
    return [
        p
        for p in folder.iterdir()
        if p.is_file() and p.suffix.lower() in _IMAGE_EXTS
    ]


def resolve_bg_source(
    bg_library: Path, bg_name: str, profile: ProjectProfile
) -> Optional[Path]:
    """Return the highest-version source image for ``bg_name`` (never a .psd)."""
    if not bg_name:
        return None

    folder = bg_folder(bg_library, bg_name)
    if folder is not None:
        # The BG has a dedicated folder: its contents are authoritative. An
        # empty folder means the BG isn't ready — never fall back to another
        # BG's file (that suffix/number collisions could otherwise mismatch).
        imgs = _images_in(folder)
        return highest_version(imgs, profile.bg_version_regex) if imgs else None

    # Only when there is NO per-BG folder do we try the legacy flat layout.
    return _lenient_flat(bg_library, bg_name, profile)


def bg_psd_path(source: Path, bg_name: str, profile: ProjectProfile) -> Path:
    """Where a converted BG PSD lives — same folder as the source image."""
    return source.parent / profile.bg_psd_template.format(bg=bg_name)


def resolve_bg_psd(
    bg_library: Path, bg_name: str, profile: ProjectProfile
) -> Optional[Path]:
    """Return the highest-version existing PSD in the BG's folder, or None.

    Used when BG->PSD conversion is off: a pre-made PSD is imported as-is.
    """
    folder = bg_folder(bg_library, bg_name)
    if folder is None:
        return None
    psds = [
        p for p in folder.iterdir()
        if p.is_file() and p.suffix.lower() == ".psd"
    ]
    return highest_version(psds, profile.bg_version_regex) if psds else None


# --- legacy flat fallback -------------------------------------------------
def _digits(text: str) -> Optional[str]:
    """Return the first run of digits in *text* as an int-normalised string."""
    m = re.search(r"(\d+)", text)
    return str(int(m.group(1))) if m else None


def _lenient_flat(
    bg_library: Path, bg_name: str, profile: ProjectProfile
) -> Optional[Path]:
    """Best-effort fallback: find a BG image anywhere under a flat library.

    Parameters
    ----------
    bg_library : Path
        Root of the shared BG library.
    bg_name : str
        The BG name from Notion to match.
    profile : ProjectProfile
        Current project profile (unused here but kept for signature parity).

    Returns
    -------
    Path or None
        The single confident match, or ``None`` if zero/ambiguous.
    """
    if not bg_library.is_dir():
        return None
    files = [
        p for p in bg_library.rglob("*")
        if p.is_file() and p.suffix.lower() in _IMAGE_EXTS
    ]
    if not files:
        return None
    name_l = bg_name.strip().lower()
    num = _digits(bg_name)

    def matches(p: Path) -> bool:
        """Whether file *p* plausibly corresponds to the wanted BG."""
        stem = p.stem.lower()
        if name_l and name_l in stem:
            return True
        if num is not None and "bg" in stem:
            return any(str(int(t)) == num for t in re.findall(r"\d+", stem))
        return False

    matched = [p for p in files if matches(p)]
    if not matched:
        return None
    return highest_version(matched, profile.bg_version_regex)
