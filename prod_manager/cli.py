"""Command line for the production manager.

The CLI is the honest interface to the engine: ``plan`` prints exactly what
would happen and changes nothing, ``apply`` does the same run for real but
only with an explicit ``--yes``.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Dict, List, Optional

from animprod_core import history
from animprod_core.config import CoreConfig
from animprod_core.dcc.apps import probe_all
from animprod_core.dcc.harmony import availability as harmony_availability
from animprod_core.fsops import undo_journal
from animprod_core.plan import ApplyReport, Plan

from .service import ProdManager

PHASES = ("create", "organise", "update", "all")


def _emit_json(payload: Dict) -> None:
    """Print one JSON object to stdout (the only stdout in --json mode)."""
    print(json.dumps(payload, indent=2, default=str))


def _plan_payload(plan: Plan) -> Dict:
    """Serialise a plan for machine consumption."""
    return {
        "actions": [
            {
                "kind": a.kind,
                "shot": a.shot,
                "summary": a.summary,
                "reason": a.reason,
                "risk": a.risk,
                "selected": a.selected,
                "payload": a.payload,
            }
            for a in plan.sorted_for_review()
        ],
        "counts_by_kind": plan.counts_by_kind(),
        "warnings": list(plan.warnings),
        "notes": list(plan.notes),
    }


def _report_payload(report: ApplyReport) -> Dict:
    """Serialise an apply/replay report for machine consumption."""
    return {
        "applied": report.applied,
        "failed": report.failed,
        "skipped": report.skipped,
        "dry_run": report.dry_run,
        "journal": report.journal_path,
    }


def _build(manager: ProdManager, phase: str, args) -> Plan:
    """Build the plan for *phase* (create/organise/update/all) from *args*."""
    only = args.shot or None
    if phase == "create":
        return manager.plan_create(seed_templates=args.seed, only=only)
    if phase == "organise":
        return manager.plan_organise(rename=not args.no_rename, only=only)
    if phase == "update":
        return manager.plan_update(only=only)
    return manager.plan_all(
        seed_templates=args.seed, rename=not args.no_rename, only=only
    )


def _print_plan(plan: Plan) -> None:
    """Print a plan for human review: warnings, grouped actions and notes."""
    if plan.warnings:
        print("\nWarnings")
        for warning in plan.warnings:
            print(f"  ! {warning}")
    if not plan.actions:
        print("\nNothing to do -- disk and tracker already agree.")
    else:
        print(f"\nProposed actions ({len(plan.actions)})")
        current = object()
        for action in plan.sorted_for_review():
            if action.shot != current:
                current = action.shot
                print(f"\n  [{action.shot or 'project'}]")
            mark = {"safe": " ", "caution": "~", "destructive": "!"}.get(action.risk, " ")
            print(f"   {mark} {action.summary}")
            if action.reason:
                print(f"       why: {action.reason}")
        counts = plan.counts_by_kind()
        print("\n  totals: " + ", ".join(f"{k}={v}" for k, v in sorted(counts.items())))
    if plan.notes:
        print(f"\nFor review by a human ({len(plan.notes)}) -- no action proposed")
        for note in plan.notes:
            print(f"  - {note}")


def cmd_status(manager: ProdManager, args) -> int:
    """Print each shot's tracker status and file counts. Returns an exit code."""
    manager.refresh()
    profile = manager.profile
    states = manager.states
    if args.json:
        _emit_json({
            "project_root": manager.config.project_root,
            "profile": profile.name,
            "notion_error": manager.notion_error,
            "shots": {
                "total": len(states),
                "on_disk": sum(1 for s in states.values() if s.on_disk),
                "in_tracker": sum(1 for s in states.values() if s.in_notion),
            },
            "rows": manager.summary_rows(),
        })
        return 0
    print(f"\nProject : {manager.config.project_root}")
    print(f"Profile : {profile.name}")
    print(f"Shots   : {len(states)} "
          f"({sum(1 for s in states.values() if s.on_disk)} on disk, "
          f"{sum(1 for s in states.values() if s.in_notion)} in the tracker)")
    if manager.notion_error:
        print(f"Notion  : {manager.notion_error}")
    stages = profile.derivable_stages()
    header = f"{'shot':10} {'where':10} " + " ".join(f"{s.key[:8]:>9}" for s in stages)
    print("\n" + header)
    print("-" * len(header))
    for code in sorted(states):
        state = states[code]
        cells = []
        for stage in stages:
            stage_state = state.stage(stage.key)
            files = len(stage_state.files) if stage_state else 0
            value = (stage_state.notion_value or "-") if stage_state else "-"
            cells.append(f"{value[:5]:>5}/{files:<3}")
        print(f"{code:10} {state.origin:10} " + " ".join(cells))
    print("\n(cells are tracker-status/file-count)")
    return 0


def cmd_plan(manager: ProdManager, args) -> int:
    """Print what the given phase would do, changing nothing. Returns an exit code."""
    manager.refresh()
    plan = _build(manager, args.phase, args)
    if args.json:
        _emit_json({"phase": args.phase, "dry_run": True, "plan": _plan_payload(plan)})
        return 0
    _print_plan(plan)
    print("\nThis was a plan only -- nothing has changed.")
    return 0


def cmd_apply(manager: ProdManager, args) -> int:
    """Apply the plan for real, but only with ``--yes``. Returns an exit code."""
    manager.refresh()
    plan = _build(manager, args.phase, args)
    if args.safe_only:
        for action in plan.actions:
            if action.risk != "safe":
                action.selected = False

    if not args.json:
        _print_plan(plan)
    if not plan.actions:
        if args.json:
            _emit_json({"phase": args.phase, "applied": False, "plan": _plan_payload(plan)})
        return 0
    if not args.yes:
        if args.json:
            _emit_json({
                "phase": args.phase,
                "applied": False,
                "reason": "needs --yes",
                "would_apply": len(plan.selected_actions),
                "plan": _plan_payload(plan),
            })
        else:
            print("\nRe-run with --yes to apply these actions for real.")
        return 0

    if not args.json:
        print(f"\nApplying {len(plan.selected_actions)} action(s)...\n")
    report = manager.apply(plan, dry_run=False)
    if args.json:
        _emit_json({"phase": args.phase, "applied": True, "report": _report_payload(report)})
    else:
        print(f"\napplied={report.applied} failed={report.failed}")
        if report.journal_path:
            print(f"journal: {report.journal_path}")
            print("undo with:  python -m prod_manager undo " + report.journal_path)
    return 1 if report.failed else 0


def cmd_undo(manager: ProdManager, args) -> int:
    """Reverse a previously applied run from its journal. Returns an exit code."""
    log = None if args.json else print
    count = undo_journal(Path(args.journal), log=log)
    if args.json:
        _emit_json({"undone": count, "journal": args.journal})
    else:
        print(f"\nundone {count} action(s)")
    return 0


def cmd_replay(manager: ProdManager, args) -> int:
    """Reproduce a previously applied run from its journal.

    Default is a preview; ``--script`` prints an equivalent shell script, and
    ``--yes`` re-applies the recorded actions (writing a fresh journal).
    """
    journal = Path(args.journal)
    records = history.load_journal(journal)
    if args.script:
        script = history.to_shell_script(records)
        if args.json:
            _emit_json({"journal": args.journal, "script": script})
        else:
            print(script, end="")
        return 0

    plan = history.records_to_plan(records)
    if not args.yes:
        if args.json:
            _emit_json({
                "journal": args.journal,
                "replayed": False,
                "reason": "needs --yes",
                "plan": _plan_payload(plan),
            })
        else:
            print(f"\n{len(plan.actions)} recorded action(s) to replay:\n")
            for action in plan.actions:
                print(f"  {action.kind:7} {action.summary}")
            print("\nRe-run with --yes to replay for real (writes a fresh journal),")
            print("or --script to print an equivalent shell script.")
        return 0

    if not args.json:
        print(f"\nReplaying {len(plan.actions)} action(s)...\n")
    report = history.replay(
        journal,
        manager.build_registry(),
        dry_run=False,
        journal_dir=manager.config.journal_dir(),
        log=(None if args.json else print),
    )
    if args.json:
        _emit_json({"journal": args.journal, "replayed": True, "report": _report_payload(report)})
    else:
        print(f"\nreplayed={report.applied} failed={report.failed}")
        if report.journal_path:
            print(f"journal: {report.journal_path}")
    return 1 if report.failed else 0


def cmd_notion_doctor(manager: ProdManager, args) -> int:
    """Diagnose 'it cannot find my database' without changing anything."""
    client = manager.client
    if client is None:
        if args.json:
            _emit_json({"ok": False, "error": "no Notion token configured"})
        else:
            print("No Notion token configured. Set one with:")
            print("  python -m prod_manager config --token secret_...")
        return 1
    if args.json:
        _emit_json({"database": client.database_id, "diagnosis": list(client.diagnose())})
        return 0
    print(f"\nDiagnosing database {client.database_id}\n")
    for line in client.diagnose():
        print("  " + line)
    print("\n  Note: reading needs 'Read content'; the Update Notion phase also")
    print("  needs 'Update content' on the integration. A missing update")
    print("  capability shows up as a 403 on the first real write.")
    print()
    return 0


def cmd_apps(manager: ProdManager, args) -> int:
    """Report which creative apps are installed. Returns an exit code."""
    probes = probe_all()
    harmony = harmony_availability()
    if args.json:
        _emit_json({
            "applications": [
                {
                    "name": info.name,
                    "installed": info.installed,
                    "path": str(info.path) if info.path else None,
                }
                for info in probes
            ],
            "harmony": {
                "available": getattr(harmony, "available", None),
                "message": harmony.message,
            },
        })
        return 0
    print("\nCreative applications on this machine")
    for info in probes:
        print(f"  {'OK ' if info.installed else '-- '} {info.describe()}")
    print("\nHarmony: " + harmony.message)
    return 0


def cmd_config(manager: ProdManager, args) -> int:
    """Show or set stored settings, then print them. Returns an exit code."""
    config = manager.config
    if args.project:
        config.project_root = str(Path(args.project).expanduser().resolve())
    if args.database:
        config.notion_database_id = args.database
    if args.token:
        config.notion_token = args.token
    if args.project or args.database or args.token:
        config.save()
        if not args.json:
            print(f"saved -> {config.path}")
    if args.json:
        _emit_json({
            "path": str(config.path),
            "project_root": config.project_root,
            "database": config.notion_database_id,
            "token_set": config.has_notion_token(),
            "dry_run": config.dry_run,
            "write_allowlist": list(config.notion_write_allowlist or []),
        })
        return 0
    print(f"\nproject_root : {config.project_root}")
    print(f"database     : {config.notion_database_id}")
    print(f"token        : {'set' if config.has_notion_token() else 'NOT SET'}")
    print(f"dry_run      : {config.dry_run}")
    print(f"write allowlist: {', '.join(config.notion_write_allowlist) or '(none)'}")
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    """Parse arguments and dispatch to the chosen command.

    Parameters
    ----------
    argv : list of str, optional
        Arguments to parse; defaults to ``sys.argv``.

    Returns
    -------
    int
        The chosen command's exit code.
    """
    parser = argparse.ArgumentParser(
        prog="prod_manager",
        description="Notion-driven creation, organisation and tracking of "
                    "animation production files.",
    )
    parser.add_argument("--project", help="Production root folder (overrides config)")
    # --json is accepted both before the subcommand and after it (via `common`).
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true", default=argparse.SUPPRESS,
                        help="Emit machine-readable JSON instead of human text (for agents)")
    parser.add_argument("--json", action="store_true", default=False, help=argparse.SUPPRESS)
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("status", parents=[common],
                   help="Show every shot, its tracker status and its files")

    for name, help_text in (("plan", "Show what would change (changes nothing)"),
                            ("apply", "Do it for real (requires --yes)")):
        p = sub.add_parser(name, parents=[common], help=help_text)
        p.add_argument("phase", nargs="?", default="all", choices=PHASES)
        p.add_argument("--shot", action="append", help="Limit to this shot code (repeatable)")
        p.add_argument("--seed", action="store_true", help="Also seed template files")
        p.add_argument("--no-rename", action="store_true", help="Skip rename proposals")
        if name == "apply":
            p.add_argument("--yes", action="store_true", help="Actually apply")
            p.add_argument("--safe-only", action="store_true",
                           help="Apply only additive (safe) actions")

    p = sub.add_parser("undo", parents=[common], help="Reverse a previously applied run")
    p.add_argument("journal")

    p = sub.add_parser("replay", parents=[common],
                       help="Reproduce a previously applied run from its journal")
    p.add_argument("journal")
    p.add_argument("--yes", action="store_true", help="Re-apply the recorded actions for real")
    p.add_argument("--script", action="store_true",
                   help="Print an equivalent shell script instead of replaying")

    sub.add_parser("apps", parents=[common],
                   help="Report which creative apps are installed")
    sub.add_parser("notion-doctor", parents=[common],
                   help="Diagnose Notion token / sharing / database id problems")

    p = sub.add_parser("config", parents=[common], help="Show or set stored settings")
    p.add_argument("--project", dest="project", help="Set the production root")
    p.add_argument("--database", help="Set the Notion database id or URL")
    p.add_argument("--token", help="Set the Notion integration token")

    args = parser.parse_args(argv)

    config = CoreConfig.load("prod_manager")
    if getattr(args, "project", None) and args.command != "config":
        config.project_root = str(Path(args.project).expanduser().resolve())
    # In --json mode stdout must be a single JSON object, so silence the
    # engine's progress logging (which otherwise prints free text).
    log = (lambda *a: None) if args.json else print
    manager = ProdManager(config=config, log=log)

    handlers = {
        "status": cmd_status, "plan": cmd_plan, "apply": cmd_apply,
        "undo": cmd_undo, "replay": cmd_replay, "apps": cmd_apps,
        "config": cmd_config, "notion-doctor": cmd_notion_doctor,
    }
    return handlers[args.command](manager, args)


if __name__ == "__main__":
    sys.exit(main())
