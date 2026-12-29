"""Proposal/approval engine shared by every automation in this repo.

Nothing in these apps mutates the filesystem or Notion directly. Every
would-be change is first expressed as an :class:`Action` and collected into a
:class:`Plan`; the user reviews the plan, deselects anything they disagree
with, and only then is it applied. This is the "propose, then apply" contract
and it is the reason the apps are safe to run against a live production tree.

Applying is also journalled (JSONL) so reversible actions -- moves, renames,
folder creation, Notion property writes -- can be undone after the fact.
"""

from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional

# --- Action kinds ---------------------------------------------------------
# Each kind is handled by one executor registered in an ExecutorRegistry.
KIND_MKDIR = "mkdir"
KIND_MOVE = "move"
KIND_RENAME = "rename"
KIND_COPY = "copy"
KIND_NOTION_SET = "notion_set"
KIND_SCRIPT = "script"

# --- Risk tiers -----------------------------------------------------------
# Drives sort order, colour in the GUI, and whether an action is selected by
# default. Nothing destructive is ever selected by default.
RISK_SAFE = "safe"           # creates something new; nothing existing changes
RISK_CAUTION = "caution"     # moves/renames/writes over existing state
RISK_DESTRUCTIVE = "destructive"  # loses data if wrong

_RISK_ORDER = {RISK_SAFE: 0, RISK_CAUTION: 1, RISK_DESTRUCTIVE: 2}

STATUS_PENDING = "pending"
STATUS_APPLIED = "applied"
STATUS_FAILED = "failed"
STATUS_SKIPPED = "skipped"


@dataclass
class Action:
    """One proposed change, with everything needed to show it and apply it."""

    kind: str
    summary: str                       # one line, shown in the review table
    payload: Dict = field(default_factory=dict)
    shot: str = ""                     # grouping key ("" = project-level)
    detail: str = ""                   # multi-line context, shown on expand
    reason: str = ""                   # WHY this was proposed
    risk: str = RISK_SAFE
    source: str = ""                   # which rule proposed it
    selected: bool = True
    status: str = STATUS_PENDING
    result: str = ""
    error: str = ""

    def __post_init__(self) -> None:
        """Deselect destructive actions by default (opt-in, never opt-out)."""
        # Destructive work is opt-in, never opt-out.
        if self.risk == RISK_DESTRUCTIVE:
            self.selected = False

    @property
    def is_pending(self) -> bool:
        """Whether this action has not yet been applied, failed or skipped."""
        return self.status == STATUS_PENDING

    def to_json(self) -> Dict:
        """Return the action as a plain ``dict`` (for journals / JSON output)."""
        return asdict(self)


@dataclass
class Plan:
    """An ordered set of proposed actions, plus the warnings raised building it."""

    actions: List[Action] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)

    def add(self, action: Action) -> Action:
        """Append *action* to the plan and return it."""
        self.actions.append(action)
        return action

    def extend(self, actions: Iterable[Action]) -> None:
        """Append several actions to the plan."""
        self.actions.extend(actions)

    def warn(self, message: str) -> None:
        """Record a warning raised while building the plan."""
        self.warnings.append(message)

    def note(self, message: str) -> None:
        """Record a note for human review (no action proposed)."""
        self.notes.append(message)

    # ----- views ----------------------------------------------------------
    @property
    def selected_actions(self) -> List[Action]:
        """The pending actions currently selected to be applied."""
        return [a for a in self.actions if a.selected and a.is_pending]

    def by_shot(self) -> Dict[str, List[Action]]:
        """Group the actions by their shot code (``""`` = project-level)."""
        groups: Dict[str, List[Action]] = {}
        for action in self.actions:
            groups.setdefault(action.shot, []).append(action)
        return groups

    def counts_by_kind(self) -> Dict[str, int]:
        """Return a count of actions keyed by their kind."""
        counts: Dict[str, int] = {}
        for action in self.actions:
            counts[action.kind] = counts.get(action.kind, 0) + 1
        return counts

    def sorted_for_review(self) -> List[Action]:
        """Group by shot, then safest-first inside each shot."""
        return sorted(
            self.actions,
            key=lambda a: (a.shot, _RISK_ORDER.get(a.risk, 9), a.kind, a.summary),
        )

    def __len__(self) -> int:
        """Number of actions in the plan."""
        return len(self.actions)

    def __bool__(self) -> bool:
        """Truthy when the plan has at least one action."""
        return bool(self.actions)


class ExecutorRegistry:
    """Maps action kinds to the callables that perform them.

    An executor takes an :class:`Action` and returns a short result string, or
    raises to mark the action failed. It may also return an *undo record*
    (a dict) as the second element of a tuple, which is written to the journal.
    """

    def __init__(self) -> None:
        """Create an empty registry."""
        self._executors: Dict[str, Callable[[Action], object]] = {}

    def register(self, kind: str, executor: Callable[[Action], object]) -> None:
        """Register *executor* as the handler for actions of *kind*."""
        self._executors[kind] = executor

    def get(self, kind: str) -> Optional[Callable[[Action], object]]:
        """Return the executor for *kind*, or ``None`` if none is registered."""
        return self._executors.get(kind)


@dataclass
class ApplyReport:
    """Tally of an :func:`apply_plan` run: applied/failed/skipped and the journal."""

    applied: int = 0
    failed: int = 0
    skipped: int = 0
    dry_run: bool = False
    journal_path: Optional[str] = None

    @property
    def total(self) -> int:
        """Total number of actions accounted for."""
        return self.applied + self.failed + self.skipped


def apply_plan(
    plan: Plan,
    registry: ExecutorRegistry,
    dry_run: bool = True,
    journal_dir: Optional[Path] = None,
    log: Optional[Callable[[str], None]] = None,
    stamp: Optional[str] = None,
) -> ApplyReport:
    """Apply every selected, pending action.

    With ``dry_run=True`` (the default everywhere) nothing is executed -- each
    action is logged as it *would* run and left pending. Callers must opt in to
    real execution.
    """

    def emit(message: str) -> None:
        """Forward a progress line to *log* if one was supplied."""
        if log:
            log(message)

    report = ApplyReport(dry_run=dry_run)
    targets = plan.selected_actions
    if not targets:
        emit("Nothing selected to apply.")
        return report

    journal = None
    if not dry_run and journal_dir is not None:
        journal_dir.mkdir(parents=True, exist_ok=True)
        name = stamp or time.strftime("%Y%m%d-%H%M%S")
        journal = journal_dir / f"journal-{name}.jsonl"
        report.journal_path = str(journal)

    for action in targets:
        prefix = "[dry run] " if dry_run else ""
        if dry_run:
            emit(f"{prefix}{action.summary}")
            report.skipped += 1
            continue

        executor = registry.get(action.kind)
        if executor is None:
            action.status = STATUS_FAILED
            action.error = f"No executor registered for '{action.kind}'."
            report.failed += 1
            emit(f"FAILED  {action.summary} -- {action.error}")
            continue

        try:
            outcome = executor(action)
        except Exception as exc:  # noqa: BLE001 - surfaced to the user verbatim
            action.status = STATUS_FAILED
            action.error = str(exc)
            report.failed += 1
            emit(f"FAILED  {action.summary} -- {exc}")
            continue

        undo: Optional[Dict] = None
        if isinstance(outcome, tuple):
            message, undo = (list(outcome) + [None])[:2]
        else:
            message = outcome
        action.status = STATUS_APPLIED
        action.result = str(message or "done")
        report.applied += 1
        emit(f"OK      {action.summary}")

        if journal is not None:
            record = {
                "time": time.time(),
                "kind": action.kind,
                "shot": action.shot,
                "summary": action.summary,
                "payload": action.payload,
                "undo": undo,
            }
            with journal.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(record) + "\n")

    return report
