"""Version resolution for versioned files.

Version format differs by folder (Exports uses lowercase vNNN; BGs use
uppercase VNNN or a trailing "_NNinitials" form). Everything is matched
case-insensitively and the HIGHEST version always wins. Candidates are never
merged or treated separately.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Iterable, List, Optional, Tuple


def _version_of(name: str, pattern: str) -> Optional[int]:
    """Return the highest numeric version found in ``name`` for ``pattern``."""
    best: Optional[int] = None
    for m in re.finditer(pattern, name):
        for val in m.groupdict().values():
            if val is not None and val.isdigit():
                n = int(val)
                best = n if best is None else max(best, n)
    return best


def highest_version(
    files: Iterable[Path], pattern: str
) -> Optional[Path]:
    """Pick the file with the highest version number.

    Files with no detectable version sort below any versioned file. If no
    file has a version, the last file alphabetically is returned so a single
    unversioned candidate still resolves.
    """
    candidates: List[Tuple[int, str, Path]] = []
    unversioned: List[Path] = []
    for f in files:
        if not f.is_file():
            continue
        v = _version_of(f.name, pattern)
        if v is None:
            unversioned.append(f)
        else:
            candidates.append((v, f.name.lower(), f))

    if candidates:
        candidates.sort(key=lambda t: (t[0], t[1]))
        return candidates[-1][2]
    if unversioned:
        return sorted(unversioned, key=lambda p: p.name.lower())[-1]
    return None


def next_version(files: Iterable[Path], pattern: str, start: int = 1) -> int:
    """Return the next free version number for a set of versioned files.

    Scans ``files`` for version numbers matching ``pattern`` and returns one
    past the highest found, so a new file can be written without clobbering an
    existing version. When no file carries a detectable version, ``start`` is
    returned.

    Parameters
    ----------
    files : iterable of Path
        Candidate files to inspect (non-files are ignored).
    pattern : str
        Regex whose numeric groups hold the version (see :func:`highest_version`).
    start : int, optional
        The version to return when nothing matches. Defaults to ``1``.

    Returns
    -------
    int
        One greater than the highest existing version, or ``start`` if none.
    """
    best: Optional[int] = None
    for f in files:
        if not f.is_file():
            continue
        v = _version_of(f.name, pattern)
        if v is not None:
            best = v if best is None else max(best, v)
    return start if best is None else best + 1
