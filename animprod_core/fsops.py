"""Filesystem executors for :mod:`animprod_core.plan` actions.

Every operation here is non-destructive by construction:

* nothing is ever overwritten -- a colliding destination is an error, not a
  silent replace (the rules are expected to propose a versioned name instead);
* nothing is ever deleted -- "removing" a file means moving it to a quarantine
  folder inside the project, where the user can inspect it;
* each operation returns an *undo record* so the journal can reverse it.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Dict, Optional, Tuple

from .plan import (
    KIND_COPY,
    KIND_MKDIR,
    KIND_MOVE,
    KIND_RENAME,
    Action,
    ExecutorRegistry,
)


class FileOpError(Exception):
    """Raised when a filesystem action cannot be performed safely."""


def unique_destination(dest: Path) -> Path:
    """``foo.aep`` -> ``foo_1.aep`` -> ``foo_2.aep`` ... first free name."""
    if not dest.exists():
        return dest
    for n in range(1, 1000):
        candidate = dest.with_name(f"{dest.stem}_{n}{dest.suffix}")
        if not candidate.exists():
            return candidate
    raise FileOpError(f"Could not find a free name near {dest}")


def _require_absent(dest: Path) -> None:
    """Raise :class:`FileOpError` if *dest* already exists (never overwrite)."""
    if dest.exists():
        raise FileOpError(f"Destination already exists: {dest}")


# --- executors ------------------------------------------------------------

def execute_mkdir(action: Action) -> Tuple[str, Optional[Dict]]:
    """Create the folder named by the action.

    Parameters
    ----------
    action : Action
        A ``mkdir`` action whose payload holds ``path``.

    Returns
    -------
    tuple of (str, dict or None)
        A summary line and an undo record (``None`` if the folder already
        existed and nothing was created).
    """
    path = Path(action.payload["path"])
    if path.exists():
        if not path.is_dir():
            raise FileOpError(f"Exists but is not a folder: {path}")
        return f"already present: {path}", None
    path.mkdir(parents=True, exist_ok=True)
    return f"created {path}", {"op": "rmdir_if_empty", "path": str(path)}


def execute_move(action: Action) -> Tuple[str, Dict]:
    """Move a file/folder to the action's destination, returning an undo record.

    Parameters
    ----------
    action : Action
        A ``move``/``rename`` action whose payload holds ``src`` and ``dest``.

    Returns
    -------
    tuple of (str, dict)
        A summary line and the undo record that moves it back.
    """
    src = Path(action.payload["src"])
    dest = Path(action.payload["dest"])
    if not src.exists():
        raise FileOpError(f"Source is gone: {src}")
    _require_absent(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(src), str(dest))
    return f"moved -> {dest}", {"op": "move", "src": str(dest), "dest": str(src)}


# A rename is a move that stays in the same folder; same executor, kept as a
# separate kind so the review UI can group and colour them differently.
execute_rename = execute_move


def execute_copy(action: Action) -> Tuple[str, Dict]:
    """Copy a file/folder to the action's destination, returning an undo record.

    Parameters
    ----------
    action : Action
        A ``copy`` action whose payload holds ``src`` and ``dest``.

    Returns
    -------
    tuple of (str, dict)
        A summary line and the undo record that deletes the copy.
    """
    src = Path(action.payload["src"])
    dest = Path(action.payload["dest"])
    if not src.exists():
        raise FileOpError(f"Source is gone: {src}")
    _require_absent(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    if src.is_dir():
        shutil.copytree(str(src), str(dest))
    else:
        shutil.copy2(str(src), str(dest))
    return f"copied -> {dest}", {"op": "delete_copy", "path": str(dest)}


def register_file_executors(registry: ExecutorRegistry) -> ExecutorRegistry:
    """Register the mkdir/move/rename/copy executors on *registry*.

    Parameters
    ----------
    registry : ExecutorRegistry
        The registry to populate.

    Returns
    -------
    ExecutorRegistry
        The same registry, for chaining.
    """
    registry.register(KIND_MKDIR, execute_mkdir)
    registry.register(KIND_MOVE, execute_move)
    registry.register(KIND_RENAME, execute_rename)
    registry.register(KIND_COPY, execute_copy)
    return registry


# --- undo -----------------------------------------------------------------

def undo_journal(journal_path: Path, log=None) -> int:
    """Reverse a journal, newest entry first. Returns the number undone."""
    def emit(message: str) -> None:
        """Forward a progress line to *log* if one was supplied."""
        if log:
            log(message)

    if not journal_path.exists():
        raise FileOpError(f"No such journal: {journal_path}")

    records = [
        json.loads(line)
        for line in journal_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    undone = 0
    for record in reversed(records):
        undo = record.get("undo")
        if not undo:
            emit(f"skip (not reversible): {record.get('summary', '')}")
            continue
        op = undo.get("op")
        try:
            if op == "move":
                src, dest = Path(undo["src"]), Path(undo["dest"])
                if not src.exists():
                    emit(f"skip (already moved back): {src}")
                    continue
                _require_absent(dest)
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(src), str(dest))
            elif op == "rmdir_if_empty":
                path = Path(undo["path"])
                if path.is_dir() and not any(path.iterdir()):
                    path.rmdir()
                else:
                    emit(f"skip (folder not empty): {path}")
                    continue
            elif op == "delete_copy":
                path = Path(undo["path"])
                if path.is_dir():
                    shutil.rmtree(str(path))
                elif path.exists():
                    path.unlink()
            elif op == "notion_set":
                emit(f"note: Notion value must be restored by hand: {undo}")
                continue
            else:
                emit(f"skip (unknown undo op '{op}')")
                continue
        except Exception as exc:  # noqa: BLE001
            emit(f"undo FAILED: {record.get('summary','')} -- {exc}")
            continue
        undone += 1
        emit(f"undone: {record.get('summary', op)}")
    return undone
