"""Data models describing shots and assets discovered on disk."""

from __future__ import annotations

import enum
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional


class ShotState(enum.Enum):
    """Derived status shown in the browser."""

    DONE = "Done"                       # .aep already present in 5_Composite
    QUEUED = "Ready for Comp"           # Notion Status flags it, not yet done
    NEEDS_PROCESSING = "Needs Processing"  # manually marked this session
    IDLE = "Idle"                       # nothing pending


class CompStatus(enum.Enum):
    """Compositing status derived from Notion (AE_COMP + READY FOR COMP)."""

    DONE = "Done"                 # AE_COMP is Done
    READY = "Ready to comp"       # READY FOR COMP is Done
    IN_PROGRESS = "In progress"   # either column is In progress
    NOT_READY = "Not ready"       # otherwise


@dataclass
class Asset:
    """One asset subfolder inside 4_Color Animation (e.g. A00006A)."""

    code: str                # full lettered code, e.g. "A00006A"
    folder: Path             # the asset subfolder
    frames: List[Path] = field(default_factory=list)  # importable stills

    @property
    def has_frames(self) -> bool:
        """Whether this asset has any importable still frames."""
        return bool(self.frames)


@dataclass
class NotionInfo:
    """Read-only snapshot pulled from Notion for a shot."""

    bgs: List[str] = field(default_factory=list)  # assigned BG(s), e.g. ["BG_27A", "BG_27B"]
    bg_animated: bool = False           # animated-BG checkbox
    queue_value: Optional[str] = None   # raw value of READY FOR COMP
    queued: bool = False                # READY FOR COMP == ready value
    ae_comp_value: Optional[str] = None  # raw value of AE_COMP
    edit_ready_value: Optional[str] = None  # raw value of READY FOR EDIT
    edit_ready: bool = False            # READY FOR EDIT == ready value
    found: bool = False                 # was a matching Notion row found?

    @property
    def bg(self) -> Optional[str]:
        """First assigned BG (back-compat convenience)."""
        return self.bgs[0] if self.bgs else None


@dataclass
class Shot:
    """A shot folder (SH_A00006) and everything derived about it."""

    base_code: str           # "A00006"
    folder: Path             # the SH_* folder
    assets: List[Asset] = field(default_factory=list)
    has_aep: bool = False    # existing .aep in 5_Composite => done
    notion: NotionInfo = field(default_factory=NotionInfo)
    marked_needs_processing: bool = False  # session-only manual mark

    @property
    def state(self) -> ShotState:
        """Overall shot state: done if composited, else queued/needs/idle."""
        if self.has_aep:
            return ShotState.DONE
        if self.notion.queued:
            return ShotState.QUEUED
        if self.marked_needs_processing:
            return ShotState.NEEDS_PROCESSING
        return ShotState.IDLE

    @property
    def comp_status(self) -> CompStatus:
        """Compositing status from Notion: AE_COMP wins, then READY FOR COMP."""
        ae = (self.notion.ae_comp_value or "").strip()
        rc = (self.notion.queue_value or "").strip()
        if ae == "Done":
            return CompStatus.DONE
        if ae == "In progress":
            return CompStatus.IN_PROGRESS
        if rc == "Done":
            return CompStatus.READY
        if rc == "In progress":
            return CompStatus.IN_PROGRESS
        return CompStatus.NOT_READY

    @property
    def ready_for_edit(self) -> bool:
        """Whether Notion flags this shot ready to export into the edit (#11)."""
        return self.notion.edit_ready

    @property
    def display_name(self) -> str:
        """The shot's folder name, for display in the UI."""
        return self.folder.name
