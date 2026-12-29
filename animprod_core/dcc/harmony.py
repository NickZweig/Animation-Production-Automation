"""Toon Boom Harmony support.

Harmony is *not installed on this machine* -- ``/Applications/Toon Boom
Harmony 24 Advanced/`` holds only a leftover ``Icon`` file, no app bundle. So
this module is written to be honest about that: :func:`availability` reports
what is missing, every function that needs the application raises a clear
error naming the missing install, and the parts that do NOT need Harmony --
creating a scene by cloning a template scene folder, which is how studios
provision scenes anyway -- work regardless.

Scene layout Harmony expects (created by cloning, not synthesised):

    SCENE_NAME/
        SCENE_NAME.xstage      # the scene file (XML)
        SCENE_NAME.aux         # companion
        elements/              # drawing elements
        frames/                # rendered frames
        palette-library/
        audio/
"""

from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional

from .apps import probe

XSTAGE_EXT = ".xstage"
SCENE_SUBFOLDERS = ("elements", "frames", "palette-library", "audio")


class HarmonyUnavailable(RuntimeError):
    """Raised when an operation needs the Harmony application and it isn't there."""


@dataclass
class Availability:
    """Whether Harmony is installed, with the bundle/executable and a message."""

    installed: bool
    bundle: Optional[Path]
    executable: Optional[Path]
    message: str


def availability() -> Availability:
    """Probe for Harmony and describe what is (or is not) usable."""
    info = probe("harmony", "harmony")
    if not info.installed:
        return Availability(
            False, None, None,
            "Toon Boom Harmony is not installed (no .app bundle under "
            "/Applications). Scene cloning still works; anything that has to "
            "run inside Harmony is unavailable.",
        )
    return Availability(
        True, info.path, info.executable,
        f"Harmony found: {info.path}",
    )


def is_scene(path: Path) -> bool:
    """Whether *path* is a Harmony scene folder (contains an ``.xstage``)."""
    return path.is_dir() and any(p.suffix == XSTAGE_EXT for p in path.iterdir())


def scene_file(scene_dir: Path) -> Optional[Path]:
    """Return the ``.xstage`` file inside *scene_dir*, or ``None``."""
    if not scene_dir.is_dir():
        return None
    return next((p for p in sorted(scene_dir.iterdir()) if p.suffix == XSTAGE_EXT), None)


def clone_scene(template_dir: Path, dest_dir: Path, scene_name: str) -> Path:
    """Copy a template scene folder and rename its scene files.

    Works without Harmony installed. Only the ``.xstage``/``.aux`` filenames
    are renamed -- their XML references element folders, not the scene name.
    Verify once against a real Harmony install before trusting it in anger.
    """
    if not template_dir.is_dir():
        raise FileNotFoundError(f"No Harmony template scene at {template_dir}")
    if not scene_file(template_dir):
        raise ValueError(f"{template_dir} contains no .xstage -- not a Harmony scene.")
    if dest_dir.exists():
        raise FileExistsError(f"Already exists: {dest_dir}")

    shutil.copytree(str(template_dir), str(dest_dir))
    for child in sorted(dest_dir.iterdir()):
        if child.suffix in (XSTAGE_EXT, ".aux"):
            child.rename(child.with_name(scene_name + child.suffix))
    return dest_dir


def ensure_scene_subfolders(scene_dir: Path) -> List[Path]:
    """Create any missing standard subfolder; returns the ones created."""
    created = []
    for name in SCENE_SUBFOLDERS:
        target = scene_dir / name
        if not target.exists():
            target.mkdir(parents=True)
            created.append(target)
    return created


def run_batch_script(script_path: Path, scene_dir: Path, timeout: int = 900) -> str:
    """Run a Qt Script against a scene in Harmony's batch mode.

    Requires Harmony to be installed; raises :class:`HarmonyUnavailable`
    otherwise. Untested on this machine for exactly that reason.
    """
    state = availability()
    if not state.installed or not state.executable:
        raise HarmonyUnavailable(state.message)
    scene = scene_file(scene_dir)
    if scene is None:
        raise FileNotFoundError(f"No .xstage in {scene_dir}")
    command = [
        str(state.executable), "-batch",
        "-scene", str(scene),
        "-script", str(script_path),
    ]
    result = subprocess.run(command, capture_output=True, text=True, timeout=timeout)
    if result.returncode != 0:
        raise HarmonyUnavailable(
            (result.stderr or result.stdout or "Harmony batch run failed").strip()
        )
    return result.stdout.strip()
