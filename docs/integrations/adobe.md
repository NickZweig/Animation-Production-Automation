# Adobe (Photoshop & After Effects)

The pipeline drives Adobe Photoshop 2026 and After Effects 2026 through
**ExtendScript** (`.jsx`), dispatched from Python via `osascript`/AppleScript.
The shared bridge lives in `animprod_core/dcc/extendscript.py`; Lizards
Automation re-exports it from `lizards_automation/adobe/extendscript.py`.

## How scripts are dispatched

**Photoshop.** The `.jsx` is read as text *outside* the AppleScript `tell`
block and passed to `do javascript`. Passing a file path
(`do javascript (POSIX file …)`) fails with error `-1728`, so the text-first
approach is used instead.

**After Effects.** A cold AE launch often answers `-609 Connection is invalid`.
The bridge opens the app and polls `DoScript` until AE is scriptable before
running the real script. Because `DoScriptFile` returns a status rather than a
value, scripts that must return data write to a known result file, which Python
then reads.

## Rotoscoping (Photoshop)

For each asset subfolder, the roto script creates a new PSD, imports every
frame as its own layer, selects each layer by index, and runs the configured
`app.doAction` (producing a true vector mask per layer). The PSD is saved next
to its frames as `<asset>.psd`.

## Background conversion (Photoshop)

`run_image_to_psd()` saves a background still as a flat `<BG>.psd` in its own
folder (no action applied), reused if it already exists.

## Compositing assembly (After Effects)

The assembly script opens the template `.aep` (whose bins are pre-built with no
comps created), closes any open project without saving, finds each target bin
via `rootFolder.items`, and imports:

- the BG PSD → the stills bin,
- the roto PSDs → the Photoshop bin,
- the highest-version export + media references → the reference bin.

PSDs are imported **as merged footage** (`ImportItem.as_comp = False`). The
project is saved as `SH_<code>.aep` into `5_Composite`.

## Requirements

Photoshop 2026 and After Effects 2026 must be installed to run live. Dry Run
mode (default) exercises the whole pipeline and logs every step without
launching either app, so the logic can be verified without Adobe present.
