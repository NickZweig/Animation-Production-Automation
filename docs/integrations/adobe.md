# Adobe (Photoshop & After Effects)

The pipeline drives Adobe Photoshop and After Effects through
**ExtendScript** (`.jsx`), dispatched from Python via `osascript`/AppleScript.
The shared bridge lives in `animprod_core/dcc/extendscript.py`; Lizards
Automation re-exports it from `lizards_automation/adobe/extendscript.py`.

## Which version it targets

The app is **not locked to a single release year**. The profile fields
`photoshop_app_name` / `aftereffects_app_name` name a *preferred* release (for
example `Adobe Photoshop 2026`), but the run path passes them through
`animprod_core.dcc.apps.resolve_app_name()`, which:

1. uses the preferred name exactly when that bundle is installed — letting you
   pin a specific year; otherwise
2. falls back to the **newest installed** matching bundle (so a machine with
   only Photoshop 2027 is driven correctly, with no edit needed); and
3. if nothing matching is installed, leaves the preferred name in place so the
   failure message still names the app that was expected.

Discovery (`find_app`) scans `/Applications`, matches bundles both at the top
level and one folder down, and prefers the plainest name — so
`Adobe After Effects 2027` is chosen over `Adobe After Effects Render Engine
2027`.

The other Adobe app names on the profile (for example `premiere_app_name`)
resolve through the same mechanism, so they are version-agnostic wherever they
are used — even though only Photoshop and After Effects have live run paths
today.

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

## Premiere (launch only)

Premiere is **not scripted** — there is no ExtendScript assembly step for it.
The edit is a single **project-level** rough cut (not per shot), living in the
project's configured **Edit folder** (for Lizards, `02_EDIT` — a sibling of the
shots folder, so it is set explicitly per project in *Manage Projects*).

The **Open in Premiere** toolbar button finds the **highest-version rough-cut**
`.prproj` in that Edit folder — a `.prproj` whose name contains "rough cut"
(case-insensitive), picking the highest `V##` (so `LIZARDS_Rough cut_V05.prproj`
over `…_V04`) — and launches Premiere on it via `open -a`. Other `.prproj`
files in the folder are ignored. The app name is resolved version-agnostically
like Photoshop and After Effects, so whatever Premiere release is installed is
used. See `lizards_automation/adobe/premiere.py`.

## Requirements

A supported Photoshop and After Effects must be installed to run live; the
exact release year is resolved automatically (see *Which version it targets*
above). Dry Run mode (default) exercises the whole pipeline and logs every step
without launching either app, so the logic can be verified without Adobe
present.

For how often the Adobe scripting surface actually changes between releases —
and what to check when a new version ships — see
[Adobe versions & ExtendScript stability](adobe-versions.md).
