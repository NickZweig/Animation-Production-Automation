"""Locating and launching the DCC applications on this machine.

Kept separate from the scripting bridges so the app can tell the user exactly
what it found -- "Harmony is not installed, so those actions are unavailable"
is far more useful than a failure halfway through a run.
"""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional

APPLICATIONS = Path("/Applications")


@dataclass
class AppInfo:
    """The result of probing for one creative application on this machine."""

    key: str
    name: str
    path: Optional[Path] = None
    executable: Optional[Path] = None

    @property
    def installed(self) -> bool:
        """Whether a matching application bundle was found."""
        return self.path is not None

    def describe(self) -> str:
        """One-line human summary of where the app was found (or that it was not)."""
        where = f"found at {self.path}" if self.installed else "NOT INSTALLED"
        return f"{self.name}: {where}"


def _bundle_executable(bundle: Path) -> Optional[Path]:
    """Return the first executable inside a bundle's ``Contents/MacOS``, if any."""
    macos = bundle / "Contents" / "MacOS"
    if not macos.is_dir():
        return None
    executables = [p for p in macos.iterdir() if p.is_file() and p.stat().st_mode & 0o111]
    return executables[0] if executables else None


def find_app(*name_fragments: str) -> Optional[Path]:
    """Newest /Applications bundle whose name contains every fragment.

    Matches ``.app`` bundles both directly in /Applications and one level down
    (Adobe and Toon Boom both nest their bundles inside a versioned folder).
    A folder that merely *looks* like an install but holds no bundle -- a
    leftover after an uninstall -- is correctly reported as missing.
    """
    fragments = [f.lower() for f in name_fragments]
    candidates: List[Path] = []
    try:
        entries = sorted(APPLICATIONS.iterdir())
    except OSError:
        return None
    for entry in entries:
        if entry.suffix == ".app":
            if all(f in entry.name.lower() for f in fragments):
                candidates.append(entry)
        elif entry.is_dir():
            if not all(f in entry.name.lower() for f in fragments):
                continue
            try:
                candidates.extend(p for p in entry.iterdir() if p.suffix == ".app")
            except OSError:
                continue
    if not candidates:
        return None
    # Prefer the plainest name: "Adobe After Effects 2026" over "... Render
    # Engine 2026". Among equally plain names the last one sorts newest
    # (Photoshop 2024/2025/2026).
    shortest = min(len(c.stem) for c in candidates)
    return sorted(c for c in candidates if len(c.stem) == shortest)[-1]


def resolve_app_name(preferred: str, *fragments: str) -> str:
    """Resolve the application name to actually drive on this machine.

    Honours an exact ``preferred`` name when that bundle is installed, which
    lets a user pin a specific year (for example a studio standardised on an
    older release). When the pinned bundle is absent, falls back to the newest
    installed bundle whose name matches every fragment -- so a default such as
    ``"Adobe Photoshop 2026"`` transparently resolves to whatever Photoshop is
    present (2025, 2027, ...) rather than failing to launch. When nothing
    matching is installed, returns ``preferred`` unchanged so the downstream
    failure message still names the app the caller asked for.

    Parameters
    ----------
    preferred : str
        The configured application name, e.g. ``profile.photoshop_app_name``.
    *fragments : str
        Lower-cased substrings identifying the application family, matched the
        same way as :func:`find_app` (for example ``"photoshop"`` or
        ``"after effects"``).

    Returns
    -------
    str
        The ``.app`` bundle stem to pass to ``open -a`` / ``tell application``.
    """
    if preferred:
        exact = find_app(preferred)
        if exact is not None:
            return exact.stem
    newest = find_app(*fragments)
    return newest.stem if newest is not None else preferred


def probe(key: str, *fragments: str) -> AppInfo:
    """Probe for one application family and return an :class:`AppInfo`.

    Parameters
    ----------
    key : str
        Stable identifier for the application (e.g. ``"photoshop"``).
    *fragments : str
        Name substrings used to locate the bundle (see :func:`find_app`).

    Returns
    -------
    AppInfo
        Found path and executable, or a not-installed record.
    """
    bundle = find_app(*fragments)
    return AppInfo(
        key=key,
        name=bundle.stem if bundle else " ".join(fragments).title(),
        path=bundle,
        executable=_bundle_executable(bundle) if bundle else None,
    )


def probe_all() -> List[AppInfo]:
    """What this machine can actually be automated against."""
    return [
        probe("photoshop", "photoshop"),
        probe("aftereffects", "after effects"),
        probe("illustrator", "illustrator"),
        probe("premiere", "premiere"),
        probe("animate", "animate"),
        probe("tvpaint", "tvpaint"),
        probe("harmony", "harmony"),
    ]


def open_in_app(app_name: str, *file_paths: Path) -> str:
    """Launch an application, optionally handing it files to open.

    No scripting -- just ``open -a``. With one or more ``file_paths`` the
    application is asked to open them; with none it is simply brought up.
    ``app_name`` should already be resolved (see :func:`resolve_app_name`).

    Parameters
    ----------
    app_name : str
        The ``.app`` bundle name to launch, e.g. ``"Adobe Premiere Pro 2027"``.
    *file_paths : Path
        Files to hand to the application. May be empty.

    Returns
    -------
    str
        A human-readable description of what was launched or opened.

    Raises
    ------
    RuntimeError
        If ``open`` reports a non-zero exit status.
    """
    paths = [str(p) for p in file_paths]
    result = subprocess.run(
        ["open", "-a", app_name, *paths], capture_output=True, text=True
    )
    if result.returncode != 0:
        raise RuntimeError((result.stderr or result.stdout).strip())
    if file_paths:
        names = ", ".join(p.name for p in file_paths)
        return f"opened {names} in {app_name}"
    return f"launched {app_name}"
