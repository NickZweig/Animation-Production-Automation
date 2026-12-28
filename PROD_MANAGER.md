# Lizards Production Manager

The second automation app. Where the first one *does* the post-production work
(Photoshop roto, After Effects assembly), this one *manages the files around
it*: it reads the Notion tracker, looks at what is actually on disk, and
proposes the folders to create, the files to move or rename, and the tracker
statuses to update.

It never changes anything on its own. Every run produces a **plan**; you tick
the lines you agree with and press Apply. File changes are journalled and can
be undone in one click.

## Run it

Three routes, most reliable first:

1. **`./run_prod_manager.sh`** — from a terminal, always works.
2. **`Launch Production Manager.command`** — double-click in Finder. Runs via
   Terminal, which already holds the file-access grant this project needs.
   This is the dependable one-click.
3. **`Production Manager.app`** — proper Dock icon, no Terminal window. Needs
   one-time setup, below.

All three reuse the existing `.venv` (PySide6 + requests); the first launch
creates it.

### The `~/Desktop` privacy block

This project lives under `~/Desktop`, which macOS privacy-protects. An
unsigned `.app` launched from Finder is denied read access there and would
normally fail **silently** — no window, no error.

The bundle's launcher is written so that cannot happen: it tries to run
directly, falls back to asking Terminal (via an Apple event — `open` is
blocked too) to run it, and if both fail it puts up a dialog explaining the
fix. A one-time "control Terminal?" prompt appears on the fallback route.

To make the icon work cleanly: **System Settings → Privacy & Security → Full
Disk Access → + → add `Production Manager.app` → toggle on → reopen.** The
bundle is ad-hoc signed (`codesign --force --sign -`) so that grant sticks;
re-sign after changing anything inside it, and re-add it if you do.

The two apps have deliberately different icons — the same lizard on an amber
ground rather than blue — so they are distinguishable in the Dock.

There is a full command line too:

```bash
.venv/bin/python -m prod_manager status              # every shot, tracker vs disk
.venv/bin/python -m prod_manager plan all            # what it would do (changes nothing)
.venv/bin/python -m prod_manager apply organise --yes
.venv/bin/python -m prod_manager undo <journal path>
.venv/bin/python -m prod_manager apps                # which creative apps are installed
.venv/bin/python -m prod_manager notion-doctor       # diagnose Notion token / sharing / id
.venv/bin/python -m prod_manager config --project ~/path/to/02_LIZARDS
```

Settings are stored at `~/.animprod/prod_manager.json` (chmod 600). On first
run it seeds itself from the first app's `~/.lizards_automation/config.json`,
so the Notion token and project path carry over automatically.

## The three phases

**Create** — every tracker row that has no folder gets the full 10-folder shot
tree; existing shots missing part of the tree get the gaps filled. With *seed
templates* ticked it also copies project templates (e.g. the AE structure
`.aep`) into empty stage folders. Everything here is additive.

**Organise** — finds files that are in the wrong place or under the wrong
name:

- deliverables in the wrong folder (`.aep` sitting in `Misc/` or `Renders/`),
- files filed under the wrong shot (`LIZARDS_SH_A00014_V01.mp4` inside
  `SH_A00015/`),
- loose files in a shot's root,
- names that don't match the convention, including the older `SH00037` form,
  which is rewritten to `LIZARDS_SH_A00037_V01`.

**Update Notion** — compares each stage's folder against its tracker column and
proposes status changes.

## What it will not do

These restrictions are in the code, not just the docs:

- **Nothing is deleted or overwritten.** A colliding destination is an error,
  never a silent replace; junk is reported for a human, never removed.
- **Only container files are renamed** — `.aep`, `.tvpp`, `.mp4`, `.mov`,
  `.pdf`. PSDs, TIFFs and frame sequences are never renamed, because renaming
  one silently breaks every After Effects project that imported it.
- **Sub-shot letters and version numbers survive a rename.** `A00001A` and
  `A00001C` share a folder but are different work, and collapsing them would
  collide.
- **Unversioned files are left alone** rather than being given an invented
  `V01`.
- **Notion is never downgraded.** A stage claiming "Done" with no files on
  disk is *reported*, never pushed backwards — files get archived, moved and
  renamed without the work being undone.
- **`CUT` and `N/A` are never touched.** They are decisions, not states.
- **"Done" is only proposed where the deliverable is unambiguous** — an `.aep`
  in `5_Composite`. Working files in a stage folder prove the stage was
  *started*, so those propose "In progress" and leave done-ness to you.
- **Notion writes obey an allowlist** (Settings → "Tracker columns this app may
  write"). An unticked column cannot be written even if a rule proposes it.

## Undo

Every applied run writes a journal to
`~/.animprod/journals/prod_manager/journal-<timestamp>.jsonl`. "Undo last run"
in the GUI, or `python -m prod_manager undo <path>`, reverses every file action
in it, newest first. **Notion writes are not reversed** — the previous value is
recorded in the journal so it can be restored by hand.

## Applications on this machine

`python -m prod_manager apps` reports what can actually be automated. As of
this build:

| App | Status |
| --- | --- |
| Photoshop / After Effects / Illustrator / Premiere 2026, Animate 2024 | installed |
| TVPaint Animation 11.7 Std | installed |
| **Toon Boom Harmony** | **not installed** |

`/Applications/Toon Boom Harmony 24 Advanced/` contains only a leftover `Icon`
file — no app bundle, no binaries. The Harmony support in
`animprod_core/dcc/harmony.py` is therefore written in two halves: scene
*cloning* (copying a template scene folder and renaming its `.xstage`/`.aux`,
which is how studios provision scenes anyway) works with no install, while
anything that has to run *inside* Harmony raises `HarmonyUnavailable` with a
clear message. Install Harmony and `run_batch_script()` becomes live — it is
untested until then, and the clone path should be verified against a real
scene before being trusted.

TVPaint has no AppleScript dictionary and its George scripting only runs from
inside the app, so `animprod_core/dcc/tvpaint.py` stays at the file level:
find the latest version, cut the next one, copy from a template.

## When Notion "can't find the database"

`python -m prod_manager notion-doctor` runs three read-only probes in the order
that isolates the cause:

1. `GET /users/me` — is the token valid? Names the integration and workspace,
   which also catches a wrong-workspace mismatch.
2. `POST /search` — what can the integration actually see? Zero results is the
   tell that the database has not been shared with it (Notion → open the
   database → ••• → Connections → add the integration). This step cannot be
   scripted; a valid token 404s until someone does it.
3. `GET /databases/{id}` — resolves once shared, and its title confirms it is
   the right database. If search listed it as a *page*, the id is the page
   containing the database, not the database itself.

Reading needs the integration's "Read content" capability; the Update Notion
phase also needs "Update content", which shows up as a 403 on the first real
write. Pasted Notion URLs are normalised to the bare 32-char id automatically
(the `?v=` view id is also 32 hex, so the query string is dropped first).

## Sharing a copy

```bash
./package.sh LizardsAutomation
```

Stages both apps minus `.venv/`, `__pycache__/`, `*.pyc`, `.DS_Store` and
logs, **aborts if anything that looks like a real Notion token is in the
tree**, re-signs the `.app` bundles (any content change invalidates the
signature), and zips with `-y` so the portable launchers still resolve.

Config lives outside the project — `~/.animprod/prod_manager.json`, chmod 600 —
so nothing shipped contains a token; `prod_manager.example.json` shows the
shape with a placeholder. The recipient needs `python3` and one internet
connection for the first launch, and must **right-click → Open** the `.app` the
first time, since a downloaded bundle carries a quarantine flag.

## Architecture

Two apps over one shared core, which is what makes a second production a
config change rather than a fork.

```
animprod_core/            shared library
  plan.py                 Action / Plan / apply / journal  -- the propose-then-apply contract
  profiles.py             ProductionProfile: folders, stages, naming, routing, app names
  naming.py               lenient filename parser + canonical name builder
  scan.py                 filesystem -> inventory (noise filtered out)
  notion.py               Notion read *and* validated write
  config.py               ~/.animprod/<app>.json, seeded from the first app
  fsops.py                filesystem executors + undo
  dcc/                    apps.py (what's installed), extendscript.py, adobe.py,
                          tvpaint.py, harmony.py

prod_manager/             this app
  state.py                joins tracker rows to shot folders
  rules/scaffold.py       CREATE
  rules/organize.py       ORGANISE
  rules/sync.py           UPDATE NOTION
  service.py              scan -> plan -> apply engine (no UI)
  cli.py, gui/            two front ends over the same engine

lizards_automation/       the first app, unchanged except that its
                          ExtendScript runner now re-exports the core's
```

`ProductionProfile` is the one place to change for a different show: folder
template, stage↔column↔file-type map, naming, routing, ignore lists and app
names all live there. Add a production by adding another instance.

## Adding a production

```python
# animprod_core/profiles.py
OTHER_SHOW = ProductionProfile(
    name="Other Show",
    project_token="OTHER",
    shots_subpath="01_ANIM/SHOTS",
    stages=[Stage("rough", "Rough", "ROUGH", "02_rough", APP_TVPAINT, [".tvpp"]), ...],
)
PROFILES[OTHER_SHOW.name] = OTHER_SHOW
```

Then set `profile_name` in `~/.animprod/prod_manager.json`.

## Tests

```bash
.venv/bin/python selftest.py
```

30 checks over naming, scanning, all three rule sets, dry run, apply, and a
full undo round-trip — in a temporary folder, with no Notion or Adobe needed.

## Verified

- Scans the live project: 59 shot folders and 71 tracker rows, which group to
  58 distinct tracker shots (the rest are lettered sub-shots) and 59 combined
  shot records.
- Create proposes nothing: every tracker shot already has a complete folder
  tree. One folder (`A00000`) has no tracker row and is reported.
- Organise proposes 40 changes on the real tree — 19 moves, 21 renames — with
  8 items reported for human review.
- Update proposes 6 tracker changes and reports 104 stages that claim progress
  no file backs up.
- Apply and undo verified on a sandbox copy: 6 file actions applied, then
  reversed to a byte-identical tree.
- **Notion writes have not been run against the live tracker yet** — the write
  path is validated against the database schema and dry-run tested, but no row
  has been changed.
