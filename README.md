# Lizards Post-Production Automation

A macOS desktop app (Python + PySide6) that automates the two repetitive
post-production steps on *Lizards*: Photoshop rotoscoping and After Effects
compositing assembly. There is **no shot database** — the only sources of
truth are Notion (read-only) and the filesystem (an `.aep` in `5_Composite`
means a shot is done).

## Run

**One-click:** double-click **`Launch Lizards Automation.command`** in this
folder. It opens a small Terminal window and launches the app; keep that window
open while you work (closing it quits the app).

There is also a **`Lizards Automation.app`** bundle (nicer Dock icon, no Terminal
window). Because the project lives under `~/Desktop` — a macOS privacy-protected
location — the first time you open the `.app`, macOS will ask to let it access
your Desktop folder; click **OK** (or grant it under System Settings → Privacy &
Security → Files and Folders / Full Disk Access). The `.command` launcher avoids
this because Terminal already has that access.

**From a shell:**

```bash
./run.sh
```

First launch creates a local `.venv` and installs PySide6 + requests, then
opens the app. To run manually:

```bash
.venv/bin/python -m lizards_automation
```

## First-time setup

1. **Open Project…** → select the project root (the `02_LIZARDS` folder).
   Shots are auto-located under `01_ANIMATION/LIZARDS_SHOTS`.
2. **Set BG Library…** → select `04_ASSETS/01_STILLS/02_BG`.
3. **Settings…** → paste your Notion integration token and click
   *Test Notion connection*. The token is stored locally at
   `~/.lizards_automation/config.json` (chmod 600) — never in source. You can
   also set `NOTION_TOKEN` in your environment, which overrides the file.
4. **Scan / Refresh** → lists all shots with derived state (Done / Ready for
   Comp / Needs Processing / Idle) and their Notion BG assignment.
5. **Tick the checkbox** on one or more shots (or use **Check queued** /
   **Check all** / **Clear**), then **Run Checked / Selected** to process them
   all in sequence. With nothing checked, it runs the highlighted row (or
   double-click a row).

**Dry run is ON by default** — the pipeline only logs what it would do. Turn
it off in Settings to actually drive Photoshop 2026 / After Effects 2026.

## What the pipeline does (per shot)

1. Skip if an `.aep` already exists in `5_Composite`.
2. Read Notion (BG assignment + `BG_DETAIL` animated checkbox + Status).
3. **Roto** — for each asset subfolder in `4_Color Animation`: new PSD, import
   every frame as its own layer, run the `LIZARDS_V05` action on each layer
   (true vector mask), save `<asset>.psd` into that subfolder.
4. **BG → PSD** — resolve the assigned BG to its folder in the library
   (`02_BG/<BG>/`), take the highest-version image, and save it as `<BG>.psd`
   in that same folder (reused if it already exists; skipped entirely if the BG
   is flagged animated).
5. **AE assembly** — open the template `.aep` (bins already built, no comps
   created) and import: BG PSD → `03_ASSETS/02_STILLS`, roto PSDs →
   `03_ASSETS/01_PS`, highest `Exports/` file + `Media/` → `04_REF`.
6. Save `SH_<code>.aep` into `5_Composite`.

## Configuration

All project-specific values (naming patterns, subfolder names, AE bin paths,
version regexes, Adobe app/action names, PSD/`.aep` filename templates) live in
`lizards_automation/project_profile.py`, isolated so a second project can be
added later without touching app logic.

## Validated live (2026-08-13)

Tested end-to-end on **SH_A00028** (10 `.tif` frames), Photoshop 2026 (27.7.0)
and After Effects 2026 (26.2.1):

- Roto produced a PSD with 10 layers, **all with true vector masks**.
- AE assembly imported BG → `03_ASSETS/02_STILLS`, PSD → `03_ASSETS/01_PS`,
  Export + Media → `04_REF`, and saved `SH_A00028.aep` into `5_Composite`.
- Re-running the shot correctly skips it (idempotent).

## Confirmed decisions

- **Frame file types & preference:** TIFF, PNG, JPG accepted. When one asset
  subfolder contains more than one type, only the single highest-preference
  type present is used — **TIFF > PNG > JPEG** — and the rest are ignored
  (e.g. TIFF+PNG+JPEG → TIFF only). Order set in
  `ProjectProfile.frame_extension_priority`.
- **BG library layout:** one folder per BG (`02_BG/BG_08/…`), named to match the
  Notion `BG` value. An empty/absent BG folder resolves to nothing (no import).
- **BG → PSD:** the BG image is saved as `<BG>.psd` in its own folder (no roto
  action), **reused** if it already exists, and that PSD is imported into AE.
- **PSD → AE import:** roto and BG PSDs imported **as merged footage**
  (`ImportItem.as_comp = False`).
- **`.aep` filename:** `SH_<code>.aep` in `5_Composite`.
- **Notion schema** (database `LIZARDS_PROD_TRACKER`, all names in
  `ProjectProfile.notion`):
  - `Shot#` (title) — includes the `SH_` prefix (`SH_A00016`, `SH_A00036B`);
    the app strips it and any asset letter to the base code.
  - `BG` (rich_text) — may list several BGs (`BG_27A, BG_27B`); each is
    resolved separately. Stray internal spaces (`BG_ 08`) are auto-cleaned.
  - `BG_animation` (checkbox) — checked = animated BG → skip static BG import.
  - `READY FOR COMP` (status) — value **Done** queues the shot for processing.
  - Paste either the bare database id or a full Notion URL — the app extracts
    the id automatically.

## Remaining open items

- **Asset subfolder naming differs from the handoff spec.** The spec described
  lettered per-asset codes (`A00006A`). On disk the subfolders are `SH_<code>`
  or `SH_<code>_<Character>` (e.g. `SH_A00028`, `SH_A00005_Lizard`,
  `SH_A00045_Bug`). The scanner accepts any subfolder name and names each PSD
  after its folder. Confirm how these map to Notion `Shot#` values once the
  Notion token is connected.
- **BG library is mostly empty.** Only some `02_BG/BG_XX/` folders contain an
  image yet, so most shots will warn "no image found for BG …" until the BGs
  are made. This is expected, not a bug.
- **Notion connected and verified.** 58 shots index; `READY FOR COMP = Done`
  currently queues `A00005` and `A00016` (A00034 is also Done in Notion but
  already has an `.aep`, so it reads as Done).
