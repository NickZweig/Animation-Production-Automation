"""Read the production tree into an inventory the rules can reason about.

Pure observation -- nothing here changes anything on disk. Noise (``.DS_Store``,
TVPaint ``*_tvpp_backup`` folders, Adobe auto-save folders) is counted but kept
out of the inventory so the rules never propose moving it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

from .naming import ParsedName, parse_name
from .profiles import ProductionProfile, Stage


@dataclass
class FileEntry:
    """One file found on disk, with its parsed name and stat metadata."""

    path: Path
    parsed: ParsedName
    size: int = 0
    mtime: float = 0.0

    @property
    def name(self) -> str:
        """The file's basename."""
        return self.path.name

    @property
    def ext(self) -> str:
        """The file's lower-cased extension (including the dot)."""
        return self.path.suffix.lower()


@dataclass
class FolderInventory:
    """What a single folder contains: direct files, nested files and subdirs."""

    name: str
    path: Path
    exists: bool = False
    files: List[FileEntry] = field(default_factory=list)      # direct children
    nested_files: List[FileEntry] = field(default_factory=list)  # deeper
    subdirs: List[Path] = field(default_factory=list)
    ignored: int = 0

    @property
    def all_files(self) -> List[FileEntry]:
        """Direct children and nested files combined."""
        return self.files + self.nested_files

    def with_ext(self, extensions: List[str], nested: bool = True) -> List[FileEntry]:
        """Return the files whose extension is in *extensions*.

        Parameters
        ----------
        extensions : list of str
            Extensions to keep (case-insensitive, with the dot).
        nested : bool, optional
            Include nested files as well as direct children.

        Returns
        -------
        list of FileEntry
            The matching files.
        """
        pool = self.all_files if nested else self.files
        wanted = {e.lower() for e in extensions}
        return [f for f in pool if f.ext in wanted]

    @property
    def is_empty(self) -> bool:
        """Whether the folder holds no files and no subdirectories."""
        return not self.all_files and not self.subdirs


@dataclass
class ShotOnDisk:
    """Everything found on disk for one shot: its folders and stray files."""

    code: str
    path: Path
    folders: Dict[str, FolderInventory] = field(default_factory=dict)
    loose_files: List[FileEntry] = field(default_factory=list)   # in the shot root
    unexpected_dirs: List[Path] = field(default_factory=list)    # not in the template

    @property
    def missing_folders(self) -> List[str]:
        """Names of template folders that do not exist for this shot."""
        return [name for name, inv in self.folders.items() if not inv.exists]

    def folder(self, name: str) -> Optional[FolderInventory]:
        """Return the inventory for folder *name*, or ``None``."""
        return self.folders.get(name)

    def evidence(self, stage: Stage) -> List[FileEntry]:
        """Files that count as this stage having been worked on."""
        inv = self.folders.get(stage.folder)
        if not inv or not inv.exists or not stage.evidence_ext:
            return []
        return inv.with_ext(stage.evidence_ext, nested=stage.nested_assets)


@dataclass
class ProjectScan:
    """The result of scanning a project: every shot plus anything foreign."""

    root: Path
    shots_root: Path
    shots: Dict[str, ShotOnDisk] = field(default_factory=dict)
    foreign_dirs: List[Path] = field(default_factory=list)  # non-shot dirs at shots root
    foreign_files: List[FileEntry] = field(default_factory=list)

    @property
    def codes(self) -> List[str]:
        """Sorted list of shot codes found."""
        return sorted(self.shots)


def _entry(path: Path, token: str) -> FileEntry:
    """Build a :class:`FileEntry` for *path*, parsing its name with *token*."""
    try:
        stat = path.stat()
        size, mtime = stat.st_size, stat.st_mtime
    except OSError:
        size, mtime = 0, 0.0
    return FileEntry(path=path, parsed=parse_name(path.name, token), size=size, mtime=mtime)


def scan_folder(path: Path, profile: ProductionProfile, max_depth: int = 3) -> FolderInventory:
    """Inventory a folder down to *max_depth*, honouring the profile's ignores.

    Parameters
    ----------
    path : Path
        The folder to scan.
    profile : ProductionProfile
        Supplies the ignore rules and project token.
    max_depth : int, optional
        How deep to descend into subfolders.

    Returns
    -------
    FolderInventory
        Direct and nested files, subdirectories and an ignored count.
    """
    inv = FolderInventory(name=path.name, path=path, exists=path.is_dir())
    if not inv.exists:
        return inv

    def walk(current: Path, depth: int) -> None:
        """Recursively collect files/subdirs from *current* at *depth*."""
        try:
            children = sorted(current.iterdir())
        except OSError:
            return
        for child in children:
            if child.is_dir():
                if profile.is_ignored_dir(child.name):
                    inv.ignored += 1
                    continue
                if depth == 0:
                    inv.subdirs.append(child)
                if depth < max_depth:
                    walk(child, depth + 1)
                continue
            if profile.is_ignored_file(child.name):
                inv.ignored += 1
                continue
            entry = _entry(child, profile.project_token)
            (inv.files if depth == 0 else inv.nested_files).append(entry)

    walk(path, 0)
    return inv


def scan_shot(path: Path, code: str, profile: ProductionProfile) -> ShotOnDisk:
    """Scan one shot folder into a :class:`ShotOnDisk`.

    Parameters
    ----------
    path : Path
        The shot's folder on disk.
    code : str
        The shot code (e.g. ``"A00001"``).
    profile : ProductionProfile
        Supplies the template folders and ignore rules.

    Returns
    -------
    ShotOnDisk
        The shot's folder inventories, loose files and unexpected dirs.
    """
    shot = ShotOnDisk(code=code, path=path)
    for folder_name in profile.shot_folders:
        shot.folders[folder_name] = scan_folder(path / folder_name, profile)

    known = set(profile.shot_folders)
    try:
        children = sorted(path.iterdir())
    except OSError:
        children = []
    for child in children:
        if child.is_dir():
            if child.name not in known and not profile.is_ignored_dir(child.name):
                shot.unexpected_dirs.append(child)
        elif not profile.is_ignored_file(child.name):
            shot.loose_files.append(_entry(child, profile.project_token))
    return shot


def resolve_shots_root(root: Path, profile: ProductionProfile) -> Path:
    """Accept either the production root or the shots folder itself."""
    pattern = re.compile(profile.shot_folder_regex)
    if any(pattern.match(p.name) for p in root.iterdir() if p.is_dir()):
        return root
    candidate = root / profile.shots_subpath
    return candidate if candidate.is_dir() else root


def scan_project(root: Path, profile: ProductionProfile) -> ProjectScan:
    """Scan a whole project into a :class:`ProjectScan`.

    Accepts either the production root or the shots folder itself (see
    :func:`resolve_shots_root`).

    Parameters
    ----------
    root : Path
        The project (or shots) folder to scan.
    profile : ProductionProfile
        Supplies the shot-folder pattern and ignore rules.

    Returns
    -------
    ProjectScan
        Every recognised shot, plus any foreign dirs/files at the shots root.

    Raises
    ------
    FileNotFoundError
        If *root* is not a directory.
    """
    root = Path(root).expanduser()
    if not root.is_dir():
        raise FileNotFoundError(f"No such project folder: {root}")
    shots_root = resolve_shots_root(root, profile)
    scan = ProjectScan(root=root, shots_root=shots_root)
    pattern = re.compile(profile.shot_folder_regex)

    for child in sorted(shots_root.iterdir()):
        if child.is_dir():
            match = pattern.match(child.name)
            if match:
                code = match.group("code").upper()
                scan.shots[code] = scan_shot(child, code, profile)
            elif not profile.is_ignored_dir(child.name):
                scan.foreign_dirs.append(child)
        elif not profile.is_ignored_file(child.name):
            scan.foreign_files.append(_entry(child, profile.project_token))
    return scan
