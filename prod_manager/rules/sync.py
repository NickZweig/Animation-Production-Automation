"""Rule set 3 -- UPDATE NOTION.

The filesystem is the evidence; the tracker is the claim. This compares them
per stage and proposes tracker edits, under three standing restrictions:

* **Never downgrade.** Missing files are reported as a mismatch, never used to
  push a status backwards -- a file can be archived, moved or renamed without
  the work being undone.
* **Never touch a terminal value.** ``CUT`` and ``N/A`` are decisions, not
  states, so they are left exactly as they are.
* **Only "Done" where the deliverable is unambiguous.** An ``.aep`` in
  ``5_Composite`` is a finished comp. Working files in a stage folder only
  prove the stage was *started*, so those propose "In progress" and leave the
  judgement of done-ness to the person who did the work.

Shots are often split into lettered sub-shots in the tracker
(``SH_A00058A/B/C``) that share one folder on disk. The same evidence
therefore speaks for each of those rows, so one proposal is made per row and
each can be approved or rejected on its own.
"""

from __future__ import annotations

from typing import Dict, List, Optional

from animprod_core.notion import NotionClient, NotionRow
from animprod_core.plan import KIND_NOTION_SET, RISK_CAUTION, Action, Plan
from animprod_core.profiles import ProductionProfile, Stage

from ..state import EV_DELIVERED, EV_NONE, EV_STARTED, ShotState, StageState

SOURCE = "sync"


def plan_sync(
    states: Dict[str, ShotState],
    profile: ProductionProfile,
    client: Optional[NotionClient] = None,
    only_codes: Optional[List[str]] = None,
) -> Plan:
    """Propose tracker-status updates for stages whose disk evidence disagrees.

    Only derivable stages are considered, and tracker claims with no file
    behind them are reported as notes rather than acted on.

    Parameters
    ----------
    states : dict of str to ShotState
        The joined disk/tracker state per shot code.
    profile : ProductionProfile
        Supplies the derivable stages and status vocabulary.
    client : animprod_core.notion.NotionClient, optional
        Used to validate option values before proposing a write.
    only_codes : list of str, optional
        Limit the plan to these shot codes.

    Returns
    -------
    Plan
        The proposed ``notion_set`` actions plus review notes.
    """
    plan = Plan()
    codes = sorted(states) if only_codes is None else sorted(only_codes)

    for code in codes:
        state = states.get(code)
        if state is None or not state.in_notion:
            continue
        for stage in profile.derivable_stages():
            stage_state = state.stage(stage.key)
            if stage_state is None:
                continue
            if stage_state.evidence == EV_NONE:
                _note_unbacked_claims(plan, profile, state, stage, stage_state)
                continue
            for row in state.rows:
                action = _propose(profile, state, row, stage, stage_state, client, plan)
                if action is not None:
                    plan.add(action)

    missing_rows = sorted(c for c, s in states.items() if s.on_disk and not s.in_notion)
    if missing_rows:
        plan.note(
            f"{len(missing_rows)} shot folder(s) with no tracker row (nothing to "
            f"update): {', '.join(missing_rows)}"
        )
    return plan


def _note_unbacked_claims(
    plan: Plan,
    profile: ProductionProfile,
    state: ShotState,
    stage: Stage,
    stage_state: StageState,
) -> None:
    """Report -- never act on -- a tracker claim with no file behind it."""
    status = profile.status
    claimed = sorted({
        f"{row.title}={row.get(stage.notion_prop)}"
        for row in state.rows
        if row.get(stage.notion_prop) in (status.in_progress, status.done)
    })
    if claimed:
        plan.note(
            f"{state.code}: {stage.notion_prop} claims {', '.join(claimed)} but "
            f"{stage.folder}/ holds no {'/'.join(stage.evidence_ext)} file."
        )


def _propose(
    profile: ProductionProfile,
    state: ShotState,
    row: NotionRow,
    stage: Stage,
    stage_state: StageState,
    client: Optional[NotionClient],
    plan: Plan,
) -> Optional[Action]:
    """Return a ``notion_set`` action for one row/stage, or ``None`` if in sync.

    Proposes advancing a stage to ``done``/``in_progress`` based on disk
    evidence, skipping rows already in a terminal status.
    """
    status = profile.status
    current = row.get(stage.notion_prop)
    if current in status.terminal:
        return None

    if stage_state.evidence == EV_DELIVERED and current != status.done:
        want = status.done
    elif stage_state.evidence == EV_STARTED and current in (None, status.not_started):
        want = status.in_progress
    else:
        return None

    if client is not None:
        options = client.status_options(stage.notion_prop)
        if options and want not in options:
            plan.warn(
                f"'{want}' is not an option on {stage.notion_prop}; "
                f"skipping {row.title}."
            )
            return None

    evidence = ", ".join(p.name for p in stage_state.files[:3])
    if len(stage_state.files) > 3:
        evidence += f", +{len(stage_state.files) - 3} more"

    return Action(
        kind=KIND_NOTION_SET,
        summary=f"{row.title}: {stage.notion_prop} '{current or 'empty'}' -> '{want}'",
        payload={
            "page_id": row.page_id,
            "prop": stage.notion_prop,
            "value": want,
            "previous": current,
        },
        shot=state.code,
        reason=f"{stage.folder}/ contains {len(stage_state.files)} file(s).",
        detail=f"evidence: {evidence}",
        risk=RISK_CAUTION,
        source=SOURCE,
    )
