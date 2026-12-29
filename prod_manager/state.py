"""Join the two sources of truth: the Notion tracker and the filesystem.

Neither is authoritative on its own. Notion knows which shots are *supposed*
to exist and what stage each is meant to be at; the filesystem knows what has
actually been made. A :class:`ShotState` is one shot seen from both sides, and
it is what every rule takes as input.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

from animprod_core.notion import NotionRow
from animprod_core.profiles import ProductionProfile, Stage
from animprod_core.scan import ProjectScan, ShotOnDisk

# Where a shot's stage stands, judged from disk alone.
EV_NONE = "none"          # nothing on disk
EV_STARTED = "started"    # work files present
EV_DELIVERED = "delivered"  # the stage's deliverable exists


@dataclass
class StageState:
    """A stage's status for one shot: evidence on disk vs. the tracker value."""

    stage: Stage
    evidence: str = EV_NONE
    files: List[Path] = field(default_factory=list)
    notion_value: Optional[str] = None

    @property
    def has_files(self) -> bool:
        """Whether any files were found for this stage."""
        return bool(self.files)


@dataclass
class ShotState:
    """One shot code, its folder, and every tracker row that refers to it.

    A shot is often split into lettered sub-shots in the tracker
    (``SH_A00058A/B/C``) while sharing a single folder on disk, so the rows are
    kept as a list. ``row`` is the primary one -- the unlettered row when there
    is one, otherwise the first letter -- and is what the summary views show;
    anything that writes back considers every row.
    """

    code: str
    disk: Optional[ShotOnDisk] = None
    rows: List[NotionRow] = field(default_factory=list)
    stages: Dict[str, StageState] = field(default_factory=dict)

    @property
    def row(self) -> Optional[NotionRow]:
        """The primary tracker row (unlettered if present, else the first)."""
        if not self.rows:
            return None
        unlettered = next((r for r in self.rows if not r.asset_letter), None)
        return unlettered or self.rows[0]

    @property
    def sub_shots(self) -> List[str]:
        """Asset letters of the lettered sub-shots in the tracker."""
        return [r.asset_letter for r in self.rows if r.asset_letter]

    @property
    def on_disk(self) -> bool:
        """Whether this shot has a folder on disk."""
        return self.disk is not None

    @property
    def in_notion(self) -> bool:
        """Whether this shot appears in the tracker."""
        return bool(self.rows)

    @property
    def path(self) -> Optional[Path]:
        """The shot's folder path, or ``None`` if it is tracker-only."""
        return self.disk.path if self.disk else None

    @property
    def origin(self) -> str:
        """Where the shot is known: ``"both"``, ``"disk only"`` or ``"notion only"``."""
        if self.on_disk and self.in_notion:
            return "both"
        return "disk only" if self.on_disk else "notion only"

    def stage(self, key: str) -> Optional[StageState]:
        """Return the :class:`StageState` for stage *key*, or ``None``."""
        return self.stages.get(key)

    def notion_value(self, prop: str) -> Optional[str]:
        """The primary row's value for tracker property *prop*, or ``None``."""
        return self.row.get(prop) if self.row else None


def _evidence_level(stage: Stage, files: List[Path]) -> str:
    """Classify a stage as none/started/delivered from the files found."""
    if not files:
        return EV_NONE
    # A stage whose deliverable is a single project file (an .aep comp, a
    # Harmony scene) counts as delivered the moment that file exists; a stage
    # made of many working files only counts as started.
    if stage.key == "comp":
        return EV_DELIVERED
    return EV_STARTED


def build_states(
    scan: ProjectScan,
    rows: List[NotionRow],
    profile: ProductionProfile,
) -> Dict[str, ShotState]:
    """One :class:`ShotState` per shot code seen on either side."""
    by_code: Dict[str, ShotState] = {}

    for code, shot in scan.shots.items():
        by_code[code] = ShotState(code=code, disk=shot)

    for row in sorted(rows, key=lambda r: (r.asset_letter or "")):
        row_code = row.base_code
        if not row_code:
            continue
        state = by_code.get(row_code)
        if state is None:
            state = by_code[row_code] = ShotState(code=row_code)
        state.rows.append(row)

    for state in by_code.values():
        for stage in profile.stages:
            files = [e.path for e in state.disk.evidence(stage)] if state.disk else []
            state.stages[stage.key] = StageState(
                stage=stage,
                evidence=_evidence_level(stage, files),
                files=files,
                notion_value=state.notion_value(stage.notion_prop),
            )
    return by_code
