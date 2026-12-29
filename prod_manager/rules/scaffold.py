"""Rule set 1 -- CREATE.

Turns the Notion tracker into folders: any shot that exists as a tracker row
but not on disk gets its full folder tree, and any existing shot missing part
of the tree gets the gaps filled. Optionally seeds a shot's starting files
from project templates.

Everything proposed here is additive -- it creates folders and copies
templates, and never touches a file that already exists -- so all of it is
:data:`RISK_SAFE`.
"""

from __future__ import annotations

from pathlib import Path
from typing import Dict, Optional

from animprod_core.plan import KIND_COPY, KIND_MKDIR, RISK_SAFE, Action, Plan
from animprod_core.profiles import ProductionProfile
from animprod_core.scan import ProjectScan

from ..state import ShotState

SOURCE = "scaffold"


def plan_scaffold(
    states: Dict[str, ShotState],
    scan: ProjectScan,
    profile: ProductionProfile,
    seed_templates: bool = False,
    only_codes: Optional[list] = None,
) -> Plan:
    """Propose the folders (and optional template files) that are missing."""
    plan = Plan()
    codes = sorted(states) if only_codes is None else sorted(only_codes)

    for code in codes:
        state = states.get(code)
        if state is None:
            continue

        if not state.on_disk:
            if not state.in_notion:
                continue
            assert state.row is not None  # in_notion guarantees a tracker row
            shot_dir = scan.shots_root / profile.shot_folder_name(code)
            plan.add(Action(
                kind=KIND_MKDIR,
                summary=f"Create shot folder {shot_dir.name}/",
                payload={"path": str(shot_dir)},
                shot=code,
                reason=f"In the tracker as '{state.row.title}' but not on disk.",
                detail=str(shot_dir),
                risk=RISK_SAFE,
                source=SOURCE,
            ))
            for folder in profile.shot_folders:
                plan.add(Action(
                    kind=KIND_MKDIR,
                    summary=f"  Create {shot_dir.name}/{folder}/",
                    payload={"path": str(shot_dir / folder)},
                    shot=code,
                    reason="Part of the standard shot tree.",
                    risk=RISK_SAFE,
                    source=SOURCE,
                ))
            continue

        assert state.disk is not None  # on_disk is True past the block above
        for folder in state.disk.missing_folders:
            plan.add(Action(
                kind=KIND_MKDIR,
                summary=f"Create {state.disk.path.name}/{folder}/",
                payload={"path": str(state.disk.path / folder)},
                shot=code,
                reason="Missing from an otherwise complete shot tree.",
                risk=RISK_SAFE,
                source=SOURCE,
            ))

    if seed_templates:
        _plan_template_seeds(plan, states, scan, profile, codes)

    _report_orphans(plan, states)
    return plan


def _plan_template_seeds(
    plan: Plan,
    states: Dict[str, ShotState],
    scan: ProjectScan,
    profile: ProductionProfile,
    codes: list,
) -> None:
    """Copy project templates into empty stage folders (never overwriting)."""
    for key, relpath in profile.templates.items():
        template = scan.root / relpath
        if not template.exists():
            plan.warn(f"Template '{key}' not found at {template} -- seeding skipped.")
            continue
        stage = profile.stage_by_key("comp") if key == "aep" else None
        if stage is None:
            continue
        name_template = profile.stage_name_templates.get(stage.key, "")
        for code in codes:
            state = states.get(code)
            if state is None or not state.on_disk:
                continue
            assert state.disk is not None  # on_disk is True here
            folder: Path = state.disk.path / stage.folder
            inventory = state.disk.folder(stage.folder)
            if inventory and inventory.all_files:
                continue    # already has work in it -- leave it alone
            dest = folder / (name_template.format(code=code) if name_template
                             else f"{code}{template.suffix}")
            plan.add(Action(
                kind=KIND_COPY,
                summary=f"Seed {stage.folder}/{dest.name} from template",
                payload={"src": str(template), "dest": str(dest)},
                shot=code,
                reason=f"'{stage.label}' folder is empty and a template exists.",
                detail=f"{template} -> {dest}",
                risk=RISK_SAFE,
                source=SOURCE,
            ))


def _report_orphans(plan: Plan, states: Dict[str, ShotState]) -> None:
    """Note the mismatches that are for a human to resolve, not the app."""
    disk_only = sorted(c for c, s in states.items() if s.on_disk and not s.in_notion)
    if disk_only:
        plan.note(
            f"{len(disk_only)} shot folder(s) have no tracker row: "
            + ", ".join(disk_only)
        )
