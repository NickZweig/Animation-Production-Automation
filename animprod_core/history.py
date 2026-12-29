"""Turn an applied-action journal back into something you can re-run.

Every real ``apply`` writes a JSONL journal (see :func:`animprod_core.plan.apply_plan`)
with one record per action: its ``kind``, ``shot``, ``summary``, ``payload``
and an ``undo`` record. That journal is already a faithful history of what was
done, so this module simply reads it back and offers two ways to reproduce it:

* :func:`replay` -- rebuild the actions into a :class:`~animprod_core.plan.Plan`
  and run them again through the normal executors (dry-run by default, and the
  replay itself is journalled so it stays reversible);
* :func:`to_shell_script` -- emit an equivalent ``mkdir``/``mv``/``cp`` script
  that reproduces the filesystem changes exactly, for the record or for running
  outside the app.

Replay re-runs the *same absolute paths* that were recorded, so it reproduces a
run on the same project/machine (e.g. after an undo, or against a restored
copy). Cross-machine portability is intentionally out of scope here.
"""

from __future__ import annotations

import json
import shlex
from pathlib import Path
from typing import Callable, Dict, List, Optional

from .plan import (
    KIND_COPY,
    KIND_MKDIR,
    KIND_MOVE,
    KIND_NOTION_SET,
    KIND_RENAME,
    Action,
    ApplyReport,
    ExecutorRegistry,
    Plan,
    apply_plan,
)


def load_journal(journal_path: Path) -> List[Dict]:
    """Read a JSONL journal into a list of records, oldest first.

    Parameters
    ----------
    journal_path : Path
        Path to a ``journal-*.jsonl`` file written by ``apply_plan``.

    Returns
    -------
    list of dict
        One decoded record per non-blank line, in file order.

    Raises
    ------
    FileNotFoundError
        If the journal does not exist.
    """
    if not journal_path.exists():
        raise FileNotFoundError(f"No such journal: {journal_path}")
    return [
        json.loads(line)
        for line in journal_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def records_to_plan(records: List[Dict]) -> Plan:
    """Rebuild a :class:`Plan` of pending actions from journal records.

    Parameters
    ----------
    records : list of dict
        Records as returned by :func:`load_journal`.

    Returns
    -------
    Plan
        A plan whose actions mirror the recorded ones (all selected, pending),
        ready to hand to :func:`~animprod_core.plan.apply_plan`.
    """
    plan = Plan()
    for record in records:
        plan.add(
            Action(
                kind=record["kind"],
                summary=record.get("summary", ""),
                payload=record.get("payload", {}),
                shot=record.get("shot", ""),
            )
        )
    return plan


def replay(
    journal_path: Path,
    registry: ExecutorRegistry,
    *,
    dry_run: bool = True,
    journal_dir: Optional[Path] = None,
    log: Optional[Callable[[str], None]] = None,
    stamp: Optional[str] = None,
) -> ApplyReport:
    """Re-run the actions recorded in a journal through the executors.

    Parameters
    ----------
    journal_path : Path
        The journal to replay.
    registry : ExecutorRegistry
        Executors to run the actions with (the same ones ``apply`` uses).
    dry_run : bool, optional
        When true (default) nothing is executed -- each action is logged as it
        *would* run, matching the rest of the app's propose-then-apply model.
    journal_dir : Path, optional
        Where to write the replay's own journal (so the replay is reversible).
    log : callable, optional
        Receives human-readable progress lines.
    stamp : str, optional
        Journal filename stamp; defaults to a timestamp.

    Returns
    -------
    ApplyReport
        The result of applying the rebuilt plan.
    """
    plan = records_to_plan(load_journal(journal_path))
    return apply_plan(
        plan,
        registry,
        dry_run=dry_run,
        journal_dir=journal_dir,
        log=log,
        stamp=stamp,
    )


def _shell_line(record: Dict) -> str:
    """Return one shell line reproducing a record, or a ``#`` comment if it has no shell form."""
    kind = record.get("kind")
    payload = record.get("payload", {})
    if kind == KIND_MKDIR:
        return f"mkdir -p {shlex.quote(str(payload['path']))}"
    if kind in (KIND_MOVE, KIND_RENAME):
        return f"mv {shlex.quote(str(payload['src']))} {shlex.quote(str(payload['dest']))}"
    if kind == KIND_COPY:
        return f"cp -R {shlex.quote(str(payload['src']))} {shlex.quote(str(payload['dest']))}"
    if kind == KIND_NOTION_SET:
        return f"# notion: {record.get('summary', 'set a tracker value')} (re-run via the app)"
    return f"# {kind}: {record.get('summary', '')} (no shell equivalent)"


def to_shell_script(records: List[Dict]) -> str:
    """Render journal records as an equivalent POSIX shell script.

    Filesystem actions become ``mkdir -p`` / ``mv`` / ``cp -R`` lines that
    reproduce the changes exactly; actions with no shell form (e.g. Notion
    writes) are emitted as ``#`` comments so the script stays a complete record.

    Parameters
    ----------
    records : list of dict
        Records as returned by :func:`load_journal`.

    Returns
    -------
    str
        A shell script, newline-terminated, beginning with ``#!/bin/sh``.
    """
    lines = [
        "#!/bin/sh",
        "# Reproduces a prod_manager run. Review before executing.",
        "set -e",
        "",
    ]
    lines.extend(_shell_line(record) for record in records)
    return "\n".join(lines) + "\n"
