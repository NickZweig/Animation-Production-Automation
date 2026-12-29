"""Rule set 2 -- ORGANISE.

Finds files that are in the wrong place or under the wrong name and proposes
the fix. It is deliberately narrow: a proposal is only made when the evidence
is unambiguous (the file's own name says which shot it belongs to, its
extension says which folder owns it). Anything it cannot be sure about is
reported as a note for a human, never moved.

Two safety rules are baked in:

* **Only container files are renamed.** ``.aep``/``.tvpp``/``.mp4`` are not
  referenced by path from inside other project files. PSDs, TIFFs and frame
  sequences are never renamed -- doing so silently breaks every After Effects
  project that imported them.
* **Nothing is overwritten or deleted.** Two files that want the same
  destination get distinct names, and junk is reported rather than removed.
"""

from __future__ import annotations

from pathlib import Path
from typing import List, Optional, Set

from animprod_core.naming import ParsedName, build_name
from animprod_core.plan import KIND_MOVE, KIND_RENAME, RISK_CAUTION, Action, Plan
from animprod_core.profiles import ProductionProfile
from animprod_core.scan import FileEntry, FolderInventory, ProjectScan, ShotOnDisk

SOURCE = "organise"


def canonical_name(
    profile: ProductionProfile, stage_key: str, code: str, parsed: ParsedName, ext: str
) -> str:
    """The one correct name for this file, or "" when it should be left alone.

    Two things are never thrown away by a rename:

    * the **sub-shot letter** -- ``A00001A`` and ``A00001C`` are different
      pieces of work that share a folder, so collapsing both to ``A00001``
      would lose that distinction and collide;
    * an existing **version number** -- so a stage that has a fixed filename
      template still keeps versioned files apart instead of renaming several
      of them onto one name.

    A file with no version at all is left alone unless its stage has a
    template, because inventing "V01" is a guess, not a correction.
    """
    full_code = code + (parsed.asset_letter or "")
    template = profile.stage_name_templates.get(stage_key)
    if parsed.version is None:
        return template.format(code=full_code) if template else ""
    tag = parsed.tags[0] if parsed.tags else ""
    return build_name(
        profile.project_token,
        full_code,
        parsed.version,
        ext,
        shot_prefix=profile.shot_prefix,
        tag=tag,
        initials=parsed.initials or "",
    )


def _stage_key_for_folder(profile: ProductionProfile, folder: str) -> str:
    """Return the stage key for *folder*, or ``""`` if none maps to it."""
    stages = profile.stages_for_folder(folder)
    return stages[0].key if stages else ""


def _route_for(profile: ProductionProfile, entry: FileEntry) -> Optional[str]:
    """Which folder this file belongs in, or None when it isn't clear."""
    ext = entry.ext
    if ext == ".tvpp":
        # A .tvpp only routes cleanly when its name says which stage it is.
        if "ANIMATIC" in entry.parsed.tags:
            return "1_Layout"
        if "ROUGH" in entry.parsed.tags:
            return "2_Rough Animation"
        if "CLEAN" in entry.parsed.tags:
            return "3_Cleanup Animation"
        return None
    return profile.default_routes.get(ext)


class _Claims:
    """Destination paths already spoken for by earlier actions in this plan."""

    def __init__(self) -> None:
        """Start with no paths claimed."""
        self._taken: Set[str] = set()

    def free(self, dest: Path) -> Path:
        """Return a free path near *dest*, versioning the name if needed, and claim it."""
        candidate = dest
        n = 1
        while str(candidate) in self._taken or candidate.exists():
            candidate = dest.with_name(f"{dest.stem}_{n}{dest.suffix}")
            n += 1
        self._taken.add(str(candidate))
        return candidate

    def is_free(self, dest: Path) -> bool:
        """Whether *dest* is neither already claimed nor present on disk."""
        return str(dest) not in self._taken and not dest.exists()


def plan_organize(
    scan: ProjectScan,
    profile: ProductionProfile,
    rename: bool = True,
    only_codes: Optional[List[str]] = None,
) -> Plan:
    """Propose moves/renames that tidy each shot's files into the right folders.

    Parameters
    ----------
    scan : ProjectScan
        The scanned project to organise.
    profile : ProductionProfile
        Supplies the folder routes and naming rules.
    rename : bool, optional
        Include rename-to-convention proposals as well as moves.
    only_codes : list of str, optional
        Limit the plan to these shot codes.

    Returns
    -------
    Plan
        The proposed move/rename actions plus review notes.
    """
    plan = Plan()
    claims = _Claims()
    codes = sorted(scan.shots) if only_codes is None else sorted(only_codes)

    for code in codes:
        shot = scan.shots.get(code)
        if shot is None:
            continue
        _plan_loose_files(plan, claims, shot, profile)
        for folder_name, inventory in shot.folders.items():
            if not inventory.exists:
                continue
            _plan_folder(plan, claims, scan, shot, folder_name, inventory, profile, rename)

    if scan.foreign_dirs:
        plan.note(
            "Folders at the shots root that are not shots: "
            + ", ".join(d.name for d in scan.foreign_dirs)
        )
    return plan


def _plan_loose_files(
    plan: Plan, claims: _Claims, shot: ShotOnDisk, profile: ProductionProfile
) -> None:
    """Files sitting directly in the shot folder, outside any subfolder."""
    for entry in shot.loose_files:
        target = _route_for(profile, entry)
        if not target:
            plan.note(f"{shot.code}: loose file with no obvious home -- {entry.name}")
            continue
        dest = claims.free(shot.path / target / entry.name)
        plan.add(Action(
            kind=KIND_MOVE,
            summary=f"Move {entry.name} -> {target}/",
            payload={"src": str(entry.path), "dest": str(dest)},
            shot=shot.code,
            reason=f"Loose in the shot folder; {entry.ext} files belong in {target}.",
            detail=f"{entry.path}\n-> {dest}",
            risk=RISK_CAUTION,
            source=SOURCE,
        ))


def _plan_folder(
    plan: Plan,
    claims: _Claims,
    scan: ProjectScan,
    shot: ShotOnDisk,
    folder_name: str,
    inventory: FolderInventory,
    profile: ProductionProfile,
    rename: bool,
) -> None:
    """Propose fixes for one folder: route stray files and rename off-convention ones."""
    stage_key = _stage_key_for_folder(profile, folder_name)

    for entry in inventory.files:
        parsed = entry.parsed

        # 1. Filed under the wrong shot entirely.
        if parsed.has_shot and not parsed.matches(shot.code) and not parsed.is_frame:
            other = _shot_named_by(scan, parsed)
            if other is not None:
                dest = claims.free(other.path / folder_name / entry.name)
                plan.add(Action(
                    kind=KIND_MOVE,
                    summary=(f"Move {folder_name}/{entry.name} -> "
                             f"{other.path.name}/{folder_name}/"),
                    payload={"src": str(entry.path), "dest": str(dest)},
                    shot=shot.code,
                    reason=(f"Filed under {shot.code} but its name says "
                            f"{other.code}."),
                    detail=f"{entry.path}\n-> {dest}",
                    risk=RISK_CAUTION,
                    source=SOURCE,
                ))
                continue
            plan.note(
                f"{shot.code}/{folder_name}: {entry.name} names shot "
                f"{parsed.shot_code or '#' + (parsed.numeric_code or '?')}, "
                "which has no folder."
            )
            continue

        # 2. In the right shot, wrong folder.
        route = _route_for(profile, entry)
        if route and route != folder_name and _may_relocate(folder_name, entry, profile):
            dest = claims.free(shot.path / route / entry.name)
            plan.add(Action(
                kind=KIND_MOVE,
                summary=f"Move {folder_name}/{entry.name} -> {route}/",
                payload={"src": str(entry.path), "dest": str(dest)},
                shot=shot.code,
                reason=f"{entry.ext} deliverables belong in {route}.",
                detail=f"{entry.path}\n-> {dest}",
                risk=RISK_CAUTION,
                source=SOURCE,
            ))
            continue

        # 3. Right place, wrong name.
        if not rename or entry.ext not in profile.renameable_extensions:
            continue
        if not parsed.has_shot:
            if entry.ext in profile.renameable_extensions:
                plan.note(
                    f"{shot.code}/{folder_name}: {entry.name} has no shot code in "
                    "its name -- left alone."
                )
            continue
        want = canonical_name(profile, stage_key, shot.code, parsed, entry.ext)
        if not want or want == entry.name:
            continue
        dest = shot.path / folder_name / want
        if not claims.is_free(dest):
            plan.note(
                f"{shot.code}/{folder_name}: {entry.name} should be {want}, "
                "but that name is taken."
            )
            continue
        claims.free(dest)
        plan.add(Action(
            kind=KIND_RENAME,
            summary=f"Rename {folder_name}/{entry.name} -> {want}",
            payload={"src": str(entry.path), "dest": str(dest)},
            shot=shot.code,
            reason="Does not match the project naming convention.",
            detail=f"parsed as: {parsed.describe()}",
            risk=RISK_CAUTION,
            source=SOURCE,
        ))


def _shot_named_by(scan: ProjectScan, parsed: ParsedName) -> Optional[ShotOnDisk]:
    """The shot this filename refers to, in either naming form."""
    if parsed.shot_code:
        return scan.shots.get(parsed.shot_code)
    if parsed.numeric_code:
        return next(
            (s for code, s in scan.shots.items() if code[1:] == parsed.numeric_code),
            None,
        )
    return None


def _may_relocate(folder_name: str, entry: FileEntry, profile: ProductionProfile) -> bool:
    """Guard against 'tidying' files that are legitimately where they are."""
    # Exports and Media are output/reference drops -- their contents are not
    # misfiled deliverables even when the extension routes elsewhere.
    if folder_name in ("Exports", "Media"):
        return False
    # Renders holds AE output; an .aep in there is a misfiled project, but a
    # rendered movie is not.
    if folder_name == "Renders" and entry.ext != ".aep":
        return False
    return True
