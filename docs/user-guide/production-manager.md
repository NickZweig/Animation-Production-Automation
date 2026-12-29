# Production Manager

Where Lizards Automation *does* the post-production work, Production Manager
*manages the files around it*. It reads the Notion tracker, looks at what is
actually on disk, and proposes the folders to create, the files to move or
rename, and the tracker statuses to update.

It never changes anything on its own. Every run produces a **plan**; you tick
the lines you agree with and press **Apply**. File changes are journalled and
can be undone in one click.

## Command line

```bash
.venv/bin/python -m prod_manager status              # every shot, tracker vs disk
.venv/bin/python -m prod_manager plan all            # what it would do (changes nothing)
.venv/bin/python -m prod_manager apply organise --yes
.venv/bin/python -m prod_manager undo <journal path>
.venv/bin/python -m prod_manager replay <journal path>           # reproduce a past run
.venv/bin/python -m prod_manager replay <journal path> --script  # ...as a shell script
.venv/bin/python -m prod_manager apps                # which creative apps are installed
.venv/bin/python -m prod_manager notion-doctor       # diagnose Notion token / sharing / id
.venv/bin/python -m prod_manager config --project ~/path/to/project
```

### Machine-readable output (`--json`)

Add `--json` to any command (before or after the verb) to get a single JSON
object on stdout instead of human text — intended for power users and agents:

```bash
.venv/bin/python -m prod_manager status --json
.venv/bin/python -m prod_manager plan organise --json
.venv/bin/python -m prod_manager apply organise --yes --json
```

Propose-then-apply is unchanged: `apply` without `--yes` reports
`"applied": false` and writes nothing. In `--json` mode the engine's progress
logging is suppressed so stdout stays a single parseable object.

Settings are stored at `~/.animprod/prod_manager.json` (chmod 600). On first run
it seeds itself from Lizards Automation's `~/.lizards_automation/config.json`, so
the Notion token and project path carry over automatically.

## The three phases

**Create** — every tracker row with no folder gets the full shot-folder tree;
existing shots missing part of the tree get the gaps filled. With *seed
templates* ticked it also copies project templates (e.g. the AE structure
`.aep`) into empty stage folders. Everything here is additive.

**Organise** — finds files in the wrong place or under the wrong name:
deliverables in the wrong folder, files filed under the wrong shot, loose files
in a shot root, and names that don't match the convention (including older
forms, which are rewritten to the canonical name).

**Update Notion** — compares each stage's folder against its tracker column and
proposes status changes.

## What it will not do

These restrictions are enforced in code, not just documented:

- **Nothing is deleted or overwritten.** A colliding destination is an error,
  never a silent replace; junk is reported for a human, never removed.
- **Only container files are renamed** — `.aep`, `.tvpp`, `.mp4`, `.mov`,
  `.pdf`. PSDs, TIFFs and frame sequences are never renamed, because renaming
  one silently breaks every After Effects project that imported it.
- **Sub-shot letters and version numbers survive a rename.**
- **Unversioned files are left alone** rather than given an invented `V01`.
- **Notion is never downgraded.** A stage claiming "Done" with no files on disk
  is *reported*, never pushed backwards.
- **`CUT` and `N/A` are never touched** — they are decisions, not states.
- **"Done" is only proposed where the deliverable is unambiguous** — an `.aep`
  in `5_Composite`. Working files propose "In progress".
- **Notion writes obey an allowlist** (Settings → "Tracker columns this app may
  write"). An unticked column cannot be written even if a rule proposes it.

## Undo

Every applied run writes a journal to
`~/.animprod/journals/prod_manager/journal-<timestamp>.jsonl`. "Undo last run"
in the GUI, or `python -m prod_manager undo <path>`, reverses every file action
in it, newest first. **Notion writes are not reversed** — the previous value is
recorded in the journal so it can be restored by hand.

## Reproducing a run

The same journal is a complete history of what was applied, so a past run can be
reproduced:

- `python -m prod_manager replay <journal>` previews the recorded actions;
  add `--yes` to re-apply them (which writes a fresh, reversible journal).
- `python -m prod_manager replay <journal> --script` prints an equivalent
  `mkdir`/`mv`/`cp` shell script that reproduces the filesystem changes exactly
  (Notion writes appear as comments, since they have no shell form).

Replay re-runs the *same paths* that were recorded, so it reproduces a run on
the same project — for example after an undo, or against a restored copy. It is
not a cross-machine migration tool.

## Creative applications

`python -m prod_manager apps` reports what can actually be automated on the
machine. Harmony support in `animprod_core/dcc/harmony.py` is split: scene
*cloning* (copying a template scene folder) works with no install, while
anything that must run *inside* Harmony raises `HarmonyUnavailable`. TVPaint
support stays at the file level because its scripting only runs from inside the
app.

## Self-test

```bash
.venv/bin/python selftest.py
```

Checks over naming, scanning, all three rule sets, dry run, apply, and a full
undo round-trip — in a temporary folder, with no Notion or Adobe needed.

## Architecture

Two apps over one shared core (`animprod_core`), which is what makes a second
production a config change rather than a fork. `ProductionProfile` (in
`animprod_core/profiles.py`) is the one place to change for a different show:
folder template, stage↔column↔file-type map, naming, routing, ignore lists and
app names all live there.
