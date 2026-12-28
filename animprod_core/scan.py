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
    path: Path
    parsed: ParsedName
    size: int = 0
    mtime: float = 0.0

    @property
    def name(self) -> str:
        return self.path.name

    @property
    def ext(self) -> str:
        return self.path.suffix.lower()


@dataclass
class FolderInventory:
    name: str
    path: Path
    exists: bool = False
    files: List[FileEntry] = field(default_factory=list)      # direct children
    nested_files: List[FileEntry] = field(default_factory=list)  # deeper
    subdirs: List[Path] = field(default_factory=list)
    ignored: int = 0

    @property
    def all_files(self) -> List[FileEntry]:
        return self.files + self.nested_files

    def with_ext(self, extensions: List[str], nested: bool = True) -> List[FileEntry]:
        pool = self.all_files if nested else self.files
        wanted = {e.lower() for e in extensions}
        return [f for f in pool if f.ext in wanted]

    @property
    def is_empty(self) -> bool:
        return not self.all_files and not self.subdirs


@dataclass
class ShotOnDisk:
    code: str
    path: Path
    folders: Dict[str, FolderInventory] = field(default_factory=dict)
    loose_files: List[FileEntry] = field(default_factory=list)   # in the shot root
    unexpected_dirs: List[Path] = field(default_factory=list)    # not in the template

    @property
    def missing_folders(self) -> List[str]:
        return [name for name, inv in self.folders.items() if not inv.exists]

    def folder(self, name: str) -> Optional[FolderInventory]:
        return self.folders.get(name)

    def evidence(self, stage: Stage) -> List[FileEntry]:
        """Files that count as this stage having been worked on."""
        inv = self.folders.get(stage.folder)
        if not inv or not inv.exists or not stage.evidence_ext:
            return []
        return inv.with_ext(stage.evidence_ext, nested=stage.nested_assets)


@dataclass
class ProjectScan:
    root: Path
    shots_root: Path
    shots: Dict[str, ShotOnDisk] = field(default_factory=dict)
    foreign_dirs: List[Path] = field(default_factory=list)  # non-shot dirs at shots root
    foreign_files: List[FileEntry] = field(default_factory=list)

    @property
    def codes(self) -> List[str]:
        return sorted(self.shots)


def _entry(path: Path, token: str) -> FileEntry:
    try:
        stat = path.stat()
        size, mtime = stat.st_size, stat.st_mtime
    except OSError:
        size, mtime = 0, 0.0
    return FileEntry(path=path, parsed=parse_name(path.name, token), size=size, mtime=mtime)


def scan_folder(path: Path, profile: ProductionProfile, max_depth: int = 3) -> FolderInventory:
    inv = FolderInventory(name=path.name, path=path, exists=path.is_dir())
    if not inv.exists:
        return inv

    def walk(current: Path, depth: int) -> None:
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
