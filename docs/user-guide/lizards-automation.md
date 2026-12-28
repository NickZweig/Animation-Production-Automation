# Lizards Automation

Automates the two repetitive post-production steps on *Lizards*: Photoshop
rotoscoping and After Effects compositing assembly. There is **no shot
database** — the only sources of truth are Notion (read-only) and the
filesystem (an `.aep` in `5_Composite` means a shot is done).

## The window

The app opens with a shot table, a project/BG-library selector, and a log
panel. Each row shows a shot, its derived **comp status**, and its Notion BG
assignment. You can resize columns, sort (shot number / ready-first / comp
status), filter by comp status, and tint rows by status.

- **Scan / Refresh** rebuilds the list from Notion + disk.
- **Check queued / Check all / Clear** select rows in bulk.
- **Run Checked / Selected** processes the ticked rows in sequence (or the
  highlighted row if nothing is ticked).
- **Open Notion** opens the tracker in a browser.
- **Open in Premiere** opens the project's rough-cut edit — the highest-version
  `*Rough cut*_V##.prproj` in the project's configured **Edit folder** — in
  Premiere. Set the Edit folder in *Manage Projects* first.
- **Dry Run** (default ON) logs the plan without touching the creative apps.

## What the pipeline does (per shot)

1. **Skip** if an `.aep` already exists in `5_Composite` (idempotent).
2. **Read Notion** — BG assignment, the animated-BG checkbox, and status.
3. **Roto** — for each asset subfolder in the color-animation stage: create a
   new PSD, import every frame as its own layer, run the configured Photoshop
   action on each layer (producing a true vector mask), and save
   `<asset>.psd` into that subfolder.
4. **BG → PSD** — resolve the assigned BG to its folder in the library, take the
   highest-version image, and save it as `<BG>.psd` in that same folder (reused
   if it already exists; skipped entirely if the BG is flagged animated). When
   BG → PSD conversion is disabled, the highest-version existing `.psd` in the
   BG folder is imported instead (falling back to the raw image if none).
5. **AE assembly** — open the template `.aep` (bins already built, no comps
   created) and import: the BG PSD, the roto PSDs, and the highest-version
   export plus media references, each into its designated bin.
6. **Save** `SH_<code>.aep` into `5_Composite`.

## Pipeline stages are toggleable

Each project can independently enable/disable the three stages (roto,
BG → PSD, AE assembly). Disabling BG → PSD does **not** stop BGs being imported
— they are still brought into the AE template from their folders.

## Frame file types

TIFF, PNG and JPG frames are accepted. When one asset subfolder contains more
than one type, only the single highest-preference type present is used —
**TIFF > PNG > JPEG** — and the rest are ignored. The order is set in
`ProjectProfile.frame_extension_priority`.

## Configuration

All project-specific values (naming patterns, subfolder names, AE bin paths,
version regexes, Adobe app/action names, PSD/`.aep` filename templates) live in
`lizards_automation/project_profile.py`, isolated so a second project can be
added without touching app logic. Multiple projects are supported, each with
its own paths, Notion token/database, AE template, and per-stage toggles.

The Notion schema mapping is documented in {doc}`../integrations/notion`; the
Photoshop/After Effects bridges in {doc}`../integrations/adobe`.
