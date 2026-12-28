# Lizards Post-Production Automation — Build Handoff

A record of what was built, how it's structured, the decisions behind it, and
the non-obvious gotchas discovered along the way. Intended as reusable context
for building a similar tool (a desktop app that automates Adobe apps and reads
from Notion). Written after the app was built and verified end-to-end.

---

## 1. What it is

A macOS desktop app (Python + PySide6 GUI) that automates two repetitive
post-production steps for a short film:

1. **Photoshop rotoscoping** — for each asset's frame sequence, build a PSD where
   every frame is a layer with a true vector mask (via a recorded Photoshop
   Action run per layer).
2. **After Effects assembly** — open a pre-built template `.aep`, import the
   roto'd PSDs + background + reference media into the correct bins, and save a
   composite `.aep` per shot.

Triggered manually per shot from the GUI. **No internal database** — the two
sources of truth are **Notion** (read-only, for shot status + BG assignment) and
**the filesystem** (an existing `.aep` in a shot's composite folder = "done").
This makes the whole thing idempotent: re-running skips already-done shots.

---

## 2. Stack & platform

- **macOS only** (uses `osascript`/AppleScript to drive Adobe apps).
- **Python 3.9+**, **PySide6** (Qt) for the GUI, **requests** for Notion.
- Adobe **Photoshop 2026** + **After Effects 2026**, automated via **ExtendScript**.
- No build step; a `run.sh` creates a local `.venv` and pip-installs deps on
  first launch.

---

## 3. Architecture (file by file)

```
lizards_automation/
├── __main__.py          # entry point; sets app + window icon
├── app_config.py        # persisted state (~/.lizards_automation/config.json)
├── project_profile.py   # ALL project-specific config, isolated (see §5)
├── models.py            # Shot / Asset / NotionInfo dataclasses + ShotState enum
├── notion.py            # read-only Notion client + id normalization
├── bg_library.py        # resolve a BG name -> source image on disk
├── versioning.py        # "highest version" file resolver (v/V NNN)
├── scanner.py           # walk shots folder, cross-reference Notion
├── pipeline.py          # per-shot orchestration (the core logic)
├── adobe/
│   ├── extendscript.py  # run .jsx against PS/AE via osascript (the bridge)
│   ├── photoshop_roto.py# roto script + "image -> PSD" script generation
│   └── aftereffects.py  # AE assembly script generation
└── gui/
    ├── main_window.py   # toolbar, shots table (w/ checkboxes), log panel
    ├── settings_dialog.py
    └── workers.py       # QThread workers (scan + pipeline) so UI stays responsive
```

**Threading:** all long work (Notion query, filesystem scan, driving Adobe) runs
in `QThread` workers that emit `message`/`finished` signals back to the UI. The
pipeline takes a `log` callback so the same code works headless or wired to the
GUI log panel.

---

## 4. The pipeline (per shot)

`pipeline.run_pipeline(shot, ...)`:

1. **Skip if done** — if a `.aep` already exists in the shot's composite folder,
   log + return (idempotent).
2. **Read Notion** (already attached during scan): BG assignment, animated
   checkbox, queue-status value.
3. **Roto** — for each asset subfolder with frames: generate + run a Photoshop
   script that creates the PSD, imports frames as layers, runs the action per
   layer, saves the PSD next to the frames.
4. **BG → PSD** — resolve the assigned BG(s) to a source image, save it as a PSD
   in the BG's own folder (reused if it already exists), import that PSD.
5. **AE assembly** — generate + run an AE script that opens the template, imports
   BG PSD + roto PSDs + highest-version export + media into named bins, saves the
   composite `.aep`.

A `dry_run` flag makes every step log what it *would* do without touching Adobe.
Default is dry-run ON, and a live run confirms in the UI first.

---

## 5. Configuration & the "isolated profile" pattern

Two config objects, deliberately separated:

- **`app_config.AppConfig`** — user/machine state persisted to
  `~/.lizards_automation/config.json` (chmod 600): last project path, last BG
  library path, Notion token, database id, dry-run flag. Token can also come from
  `NOTION_TOKEN` env var (which wins).
- **`project_profile.ProjectProfile`** — every value specific to *this* project:
  folder naming regexes, subfolder names, frame-type preferences, version
  regexes, AE bin paths, Adobe app names, action names, filename templates, and a
  nested `NotionFieldMap` (column names + queue value). Multi-project support was
  deferred, but because all project-specifics live here, adding a second project
  is a new dataclass instance rather than a code hunt.

**Lesson:** isolating project-specifics into one dataclass paid off repeatedly —
almost every "the real data differs from the spec" fix was a one-line change here.

---

## 6. Notion integration (read-only)

**Never writes back.** Queries one database, builds an index keyed by base shot
code, attaches it to scanned shots.

Gotchas that cost time (all worth designing for up front):

- **The "database id" users paste is usually a full URL.** Notion's "Copy link"
  gives `https://app.notion.com/p/<32hex>?v=<viewid>...`. Normalize it: strip the
  query string first (the `?v=` view id is *also* 32 hex — don't grab it), then
  extract the last 32-hex run from the path. Handle bare id and dashed UUID too.
- **The integration must be shared with the database.** A valid token still 404s
  until the user adds the integration under the database's ••• → Connections.
  Diagnose with `GET /v1/users/me` (token valid?) and `POST /v1/search` (returns
  0 objects until something is shared). The 404 message literally names the
  integration to connect.
- **Real schema rarely matches the spec.** Here: the title property was `Shot#`
  and included an `SH_` prefix + optional asset letter (`SH_A00036B`); there was
  no single "Status" property — instead many per-stage *status* columns
  (`READY FOR COMP`, `READY FOR PSD`, ...), each with values
  `Not started / In progress / Done`. The "queued" signal became
  `READY FOR COMP == "Done"`, made configurable.
- **A field can hold multiple values / typos.** `BG` was free text that sometimes
  listed two BGs (`"BG_27A, BG_27B"`) and sometimes had a stray space
  (`"BG_ 08"`). Split on comma, strip *internal* whitespace too.
- **Property-name mapping belongs in config**, not hardcoded — the user renamed a
  column mid-build (`BG_DETAIL` → `BG_animation` checkbox) and it was a one-line
  change.
- Use `Notion-Version: 2022-06-28`. Paginate on `has_more`/`next_cursor`. Parse
  by property `type` (title/rich_text/select/status/checkbox each differ).

---

## 7. Adobe automation — the hard-won details

This was the trickiest part. ExtendScript (`.jsx`) is generated as text with
values injected via `json.dumps` (safe string/array literals), written to a temp
file, and run via `osascript`. **The exact AppleScript incantations matter:**

- **Photoshop — pass the script as TEXT, read outside the `tell` block.**
  Passing a file object from `/var/folders` failed (`-1728`). What works:
  ```applescript
  set jsxText to (read (POSIX file "/path/to.jsx") as «class utf8»)
  tell application "Adobe Photoshop 2026"
      activate
      do javascript jsxText
  end tell
  ```
  Photoshop's `do javascript` returns the script's last expression as a string on
  stdout — usable directly.

- **After Effects — it's racy on cold launch and returns a status code, not your
  result.**
  - `DoScriptFile` raises `-609 ("Connection is invalid")` if you script AE while
    it's still launching. Fix: `open -a` the app, then poll a trivial
    `DoScript "1"` until it succeeds before sending the real script.
  - `DoScriptFile` returns `0` (a status), **not** the script's return value. To
    get results back, have the JSX **write a report to a file** and read that file
    in Python.
  - Opening a project can trigger a "save changes?" dialog. Pre-empt with
    `app.project.close(CloseOptions.DO_NOT_SAVE_CHANGES)` before `app.open(...)`.

- **AE item/folder lookup:** `app.project.items` is a *flat* list of every item;
  use `app.project.rootFolder.items` for true top-level, and recurse via
  `folder.items` for children.

- **Roto specifics (Photoshop):**
  - Select each layer by 1-based index via a low-level `ActionReference`, then
    `app.doAction(ACTION_NAME, ACTION_SET)` — the action always acts on the active
    layer, so set it explicitly each iteration.
  - Open the first frame as the base doc, convert its Background layer to a normal
    layer (`isBackgroundLayer = false`) so a vector mask can apply, then
    `duplicate` each subsequent frame's layer into it.
  - Save with `PhotoshopSaveOptions.layers = true` to keep the vector masks
    editable (the whole point — they arrive in AE as editable masks, not baked
    alpha). Verified by re-opening and checking `hasVectorMask` per layer.
  - The action must already be loaded in Photoshop's Actions panel; verify via a
    probe that enumerates action sets before running.

- **Probe-first approach:** before real runs, run harmless probes (report app
  version, list action sets, list template bins). Saved a lot of guessing.

---

## 8. Filesystem conventions & spec-vs-reality divergences

The written spec and the actual project disagreed in ways that only surfaced by
inspecting real files. Expect this and design the parsers to be lenient:

- **Shot folders:** `SH_<Letter><5 digits>` (e.g. `SH_A00016`). Spec claimed a
  different default; kept configurable.
- **Asset subfolders** inside the roto-source folder were **not** the lettered
  codes the spec described (`A00006A`) — they were descriptive
  (`SH_A00016_Lizard`, `SH_A00045_Bug`) or just the shot code. The scanner accepts
  any subfolder name and names the output PSD after it.
- **Frame types vary per shot** — sequences are exported as `.tif` *or* `.jpg`
  (same `SH_<code>_NNN` naming). A folder may contain more than one type, so a
  **preference order** was added: **TIFF > PNG > JPEG**, and only the single
  highest-preference type present in a folder is used; the rest are ignored.
- **Version formats differ by folder** — exports use lowercase `vNNN`, BGs used
  uppercase / trailing-initials forms. Always take the *highest*; match
  case-insensitively.
- **BG library got reorganized mid-build** into one folder per BG
  (`02_BG/BG_08/...`), named to match the Notion value. An empty BG folder must
  resolve to *nothing* (don't fall back to a fuzzy match — a `_01` version suffix
  once collided with BG number `1`).

**Lesson:** never trust the naming in a spec; inspect the real tree early and
make every pattern configurable + lenient.

---

## 9. GUI notes

- Shots table with **per-row checkboxes** for multi-select (check individual,
  "check all", "check queued", "clear"); the run action processes all checked
  shots in sequence, falling back to the highlighted row if none are checked.
  (Checkbox state is tracked in a `set` of shot codes and restored on repopulate;
  block `itemChanged` signals while rebuilding the table.)
- A read-only filesystem browser tab (navigation only).
- A log panel fed by the pipeline's `log` callback.
- Derived shot state shown with color: Done / Ready for Comp / Needs Processing /
  Idle. "Done" (filesystem `.aep`) always wins over Notion's queued flag.

---

## 10. Packaging & distribution (macOS)

- **`run.sh`** — `cd "$(dirname "$0")"`, create `.venv` if missing, launch. Fully
  portable.
- **`.command`** launcher — double-clickable; runs in Terminal (which already has
  file-access permissions). This is the *reliable* one-click.
- **`.app` bundle** — hand-built: `Contents/Info.plist` (with
  `CFBundleExecutable` = a shell `launcher` script + `CFBundleIconFile`), a
  `MacOS/launcher`, `PkgInfo`, and `Resources/appicon.icns`.
  - **macOS TCC gotcha:** an unsigned app bundle launched by Finder is **denied
    read access to `~/Desktop`/`Documents`/`Downloads`** — it fails with
    `Operation not permitted`. A shell/Terminal context (the `.command`) is not
    blocked. So for a project living under `~/Desktop`, the `.command` is the
    dependable launcher; the `.app` needs a one-time Files-and-Folders grant.
  - **Ad-hoc code-sign** the bundle (`codesign --force --sign - App.app`) so TCC
    grants persist and re-sign after any change to its contents.
  - Make bundle launchers **portable** by resolving their own path
    (`$(dirname "$0")`), not hardcoding an absolute path — essential before
    sharing.
- **Icon:** from a 1000×1000 PNG, generate an `.iconset` (10 sizes via `sips`),
  compile with `iconutil -c icns`, drop into `Resources`, and also
  `app.setWindowIcon(QIcon(png))` so the Dock icon is consistent when launched
  from the `.command`. Note: zsh doesn't word-split, so a `for` loop over
  "size name" pairs needs explicit commands or bash.
- **Sharing safely:** exclude `.venv/`, `__pycache__`, `*.pyc`, `.DS_Store`,
  `launch.log`; confirm no token / real `config.json` is in the tree (grep for the
  token prefix); ship `config.example.json` with a placeholder only.

---

## 11. Verified working (end-to-end, live)

- Roto produced PSDs with N layers, **all with true vector masks** (checked
  programmatically).
- AE assembly imported into the correct template bins and saved the composite.
- Idempotency: re-running a done shot skips it.
- Notion: full database indexed; queue + multi-BG + animated-checkbox all read
  correctly; URL-paste and typo tolerance working.
- Frame-type preference (TIFF>PNG>JPEG) verified on synthetic + real folders.

---

## 12. Open items / future work

- **Multi-project support** — the profile pattern is ready for it; the GUI just
  needs a project picker that selects a profile.
- **PSD → AE import mode** — currently imported as merged footage
  (`ImportItem.as_comp = False`). If editable-per-layer masks are needed in AE,
  switch to "Composition - Retain Layer Sizes" (creates an asset comp).
- **BG matching** relies on folder-name == Notion value; still lenient about
  whitespace but assumes the convention holds.
- **Error surfacing** is via the log panel + per-step warnings; no retry logic.

---

## 13. If rebuilding, the highest-value lessons

1. Put every project-specific value in one config object from day one.
2. Inspect the real filesystem and the real Notion schema *before* writing
   parsers; the spec will be wrong in small, load-bearing ways.
3. For Adobe: generate JSX as text, inject values with `json.dumps`, run via
   `osascript`; read PS scripts as text outside the `tell`; poll AE until
   scriptable; get AE results back via a file the JSX writes.
4. Probe before you run (versions, action sets, bins).
5. On macOS distribution, the `~/Desktop` TCC block is the thing that will
   confuse you — prefer a `.command`, ad-hoc sign the `.app`, keep launchers
   path-relative.
6. Keep a dry-run mode wired through the whole pipeline; it's how you test
   anything without a farm of open Adobe apps.
