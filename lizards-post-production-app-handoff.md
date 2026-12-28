# Post-Production Automation App — Handoff Spec

## Goal

A Mac desktop app (Python, PySide GUI) that automates two repetitive post-production steps on a short film ("Lizards"): Photoshop rotoscoping and After Effects compositing assembly. The app has three capabilities:

1. A file browser panel for navigating project folders (browse only — no search)
2. Photoshop roto automation
3. After Effects compositing automation

There is **no internal shot-tracking database**. The app has exactly two sources of truth:
- **Notion** (read-only) — for shot status and BG assignment
- **The filesystem itself** — an existing `.aep` in a shot's `5_Composite` folder means that shot is done

Multi-project support is intentionally deferred. Build for this single project first, but keep the values below (naming patterns, subfolder names, bin mappings) as isolated config rather than hardcoding them inline, so the app can generalize later.

---

## Pipeline (per shot)

Triggered manually per shot from the file browser — never automatically.

1. **Already processed?** Check for an existing `.aep` in the shot's `5_Composite` folder. If found, skip this shot entirely.
2. **Read Notion status** for the shot — pull its assigned BG and its `BG_DETAIL` flag (see Notion section below).
3. **Roto automation (Photoshop)** — for each asset subfolder inside `4_Color Animation`:
   - Create a new working PSD
   - Import every frame in that subfolder as its own layer
   - For each layer: set it as the active/target layer, then run the `LIZARDS_V05` Photoshop Action via ExtendScript
   - Save the PSD into that same asset subfolder, named to match it (e.g. `A00006A.psd`)
4. **AE assembly** — open the existing template `.aep` (bin structure is already built — **do not create comps**) and import:
   - BG (highest version, from the shared BG library) → `02_STILLS` bin — **skip this** if `BG_DETAIL` flags the assigned BG as animated
   - The roto'd PSD(s) from step 3 → `01_PS` bin
   - Highest-version file from `Exports/` → `04_REF` bin
   - Contents of `Media/` → `04_REF` bin
5. **Save** the assembled `.aep` into the shot's `5_Composite` folder. This is what step 1 checks for next time — it's what makes the whole pipeline idempotent across runs.

---

## Folder structure & naming

```
SH_[ProjectCode][number]/          e.g. SH_A00006
├── 1_Layout
├── 2_Rough Animation
├── 3_Cleanup Animation
├── 4_Color Animation              ← roto source + roto output
│   ├── A00006A/                   ← one subfolder per asset (or just the
│   ├── A00006B/                     shot code if there's a single asset)
│   └── A00006C/
├── 5_Composite                    ← existing .aep here = shot is done
├── BGs                            ← NOT used by the pipeline
├── Exports                        ← versioned vNNN files; highest → REF
├── Media                          ← reference video → REF
├── Misc                           ← ignore
└── Renders                        ← ignore
```

- This project's shot-folder naming (`SH_A00001`) is project-specific. The general/default pattern for future projects is `SH00001_` (5-digit zero-padded + trailing underscore) — keep this configurable.
- The shared BG library lives **outside** shot folders (in this project, under `Assets > Stills`) and should be user-selectable via the file browser, not hardcoded.
- **Version format differs by folder — this is an easy bug source:** `Exports/` uses lowercase `vNNN` (v001, v002…); BGs use uppercase `VNNN`. Wherever multiple version candidates exist, always take the highest — never merge or treat separately.

### Shot codes & assets

- Notion's `Shot#` property format is `[Letter][5-digit number]`, with an optional letter suffix per asset: `A00006`, `A00006A`, `A00006B`, `A00006C`.
- The letters represent **separate assets within one shot** (e.g. different characters/props) — not narrative sub-beats.
- The top-level shot folder is named by stripping the letter suffix — `A00006A`/`B`/`C` all map to `SH_A00006`. Only **one** `.aep` is needed per shot regardless of asset count, and all assets under a shot share the same assigned BG.
- Inside `4_Color Animation`, each asset gets its own subfolder using the **full** lettered code, and its own separate roto'd PSD (not one combined PSD per shot).
- No partial-processing state to worry about: a shot's PSDs are always complete before its `.aep` gets written, so the `.aep` check alone is a reliable "done" signal.

---

## Notion integration

- **Read-only.** The app never writes back to Notion. All status editing happens directly in Notion.
- **Auth:** a Notion internal integration token has been generated for this. Load it from a local config file or environment variable at runtime — **do not hardcode it in source.**
- **Database ID:** `3b3f4e0aab348034a6b7d4fee366882e`

**Properties used:**

| Property | Type | Purpose |
|---|---|---|
| `Shot#` | title/text | Shot identifier, format above |
| `BG` | text/select | Assigned BG name (e.g. `BG_01`) — app imports the highest version of whatever's assigned |
| `BG_DETAIL` | — | Flags whether the assigned BG is animated. If animated, the shot still runs the full pipeline (roto + AE assembly), but the static BG-import step is skipped since it's already animated inside the AE comp |
| `Status` | Status | A **"Ready for Comp"** value flags a shot as queued |

**Queueing behavior:** Notion drives *what gets marked*, not *what runs*. On scan, the app cross-references shots with `Status = Ready for Comp` against the folders it finds, and auto-marks the matching folders as needing processing in the file browser. The pipeline itself only ever runs when the user manually triggers it from the file browser — flipping the status in Notion never kicks anything off automatically.

---

## Roto automation details

- **Action file:** `LIZARDS_V05.atn` — set name `LIZARDS`, action name `LIZARDS_V05`.
- **Recorded steps:** Select Subject (Photoshop's AI subject-selection) → Make Work Path from that selection (tolerance 6px) → Make Vector Mask from that path, applied to the target/active layer.
- **Dialog suppression confirmed:** the Make Work Path step's modal-dialog toggle is off, so it runs unattended.
- **Invocation:** since this is a recorded Action (not a script), it can't be run directly — trigger it from ExtendScript:
  ```javascript
  app.doAction("LIZARDS_V05", "LIZARDS");
  ```
  Call this once per layer/frame, looping through all layers in the working PSD. Because the action always acts on the *current* target/active layer, the wrapper script must explicitly set each layer as active immediately before each call.
- **Output requirement:** every roto'd still ends up as its own layer in the PSD, each with a true vector mask (not rasterized alpha) — this is what lets the masks come into AE as editable AE masks rather than baked-in transparency.

---

## After Effects assembly details

- There's an existing **template `.aep`** with the full bin structure already built (`01_HERO COMP`, `02_PRECOMP`, `03_ASSETS` with its five subfolders, `04_REF`). The app does **not** create comps — only imports into this existing structure.
- Import mapping:
  - BG → `03_ASSETS > 02_STILLS`
  - Roto'd PSD(s) → `03_ASSETS > 01_PS`
  - Highest-version `Exports/` file + `Media/` contents → `04_REF`

---

## App-level behavior

- **Platform:** macOS, Python, **PySide** for the GUI.
- **File browser:** navigation only, no search. Used to browse the project and to point the app at the BG shared library location.
- **Persisted locally between launches:** last-used project folder path, last-used BG-library folder path, and the Notion integration token. This is the *only* persisted state — there is still no shot-status database of any kind.
- **In-session-only marking:** if a folder is marked "needs processing" manually (beyond what Notion auto-marks), that mark doesn't persist across app restarts.
- **Target application versions:** Adobe Photoshop 2026, Adobe After Effects 2026 — ExtendScript should be triggered against these exact app names (e.g. via `osascript`/AppleScript).

---

## Assumptions to verify during build

A few small details weren't pinned down explicitly and were filled with reasonable defaults — worth a quick confirm with the user rather than assuming silently:

- **Still file types** inside each asset subfolder in `4_Color Animation` — assumed to be standard raster formats (PNG/TIFF/JPG); confirm the actual extension(s) in use so the frame-import loop filters correctly.
- **Final `.aep` filename convention** when saving into `5_Composite` — not specified; a reasonable default is matching the shot code (e.g. `SH_A00006.aep`), but confirm.
- **Error handling** for edge cases (Notion unreachable, a shot with no BG assigned, an empty asset subfolder) wasn't discussed — implement sensible fallback behavior and surface errors clearly in the GUI rather than failing silently.
