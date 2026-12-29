# Using it as a Python library

The core is importable headless — nothing in `animprod_core` pulls in PySide6 —
so the whole scan → plan → apply → undo workflow is available programmatically,
with no GUI and nothing printed. The propose-then-apply contract holds: a plan
changes nothing on disk or in Notion unless it is applied with `dry_run=False`.

## High-level: `ProdManager`

{py:class}`prod_manager.service.ProdManager` is the documented entry point. Its
{py:meth}`~prod_manager.service.ProdManager.open` constructor takes explicit
settings and never reads or writes the user's stored `~/.animprod` config:

```python
from prod_manager.service import ProdManager

mgr = ProdManager.open("/path/to/production", dry_run=True)
mgr.refresh(with_notion=False)          # scan the folders (skip Notion here)

plan = mgr.plan_organise()              # propose folder/rename changes
for action in plan.sorted_for_review():
    print(action.risk, action.summary)

preview = mgr.apply(plan)               # dry_run default -> previews only
assert preview.applied == 0

report = mgr.apply(plan, dry_run=False)  # actually apply, writing a journal
print(report.applied, report.journal_path)
```

Every real apply writes a journal that
{py:func}`animprod_core.undo_journal` can reverse.

## Low-level primitives

The curated names on {py:mod}`animprod_core` are stable and composable if you
want to drive the pieces yourself:

```python
from animprod_core import (
    scan_project, DEFAULT_PROFILE,
    ExecutorRegistry, register_file_executors, apply_plan, undo_journal,
)
from prod_manager.rules.organize import plan_organize

scan = scan_project("/path/to/production", DEFAULT_PROFILE)
plan = plan_organize(scan, DEFAULT_PROFILE)

registry = register_file_executors(ExecutorRegistry())
report = apply_plan(plan, registry, dry_run=False, journal_dir="/path/to/journals")
undo_journal(report.journal_path)       # full reversal
```

## What is in scope

v1 of the public API covers the headless, file- and tracker-oriented workflow:
scanning, plan building, applying, undoing, and the read-only helpers (profiles,
naming, creative-app detection). Driving a live Adobe/Harmony session is **not**
part of the stable surface yet.
