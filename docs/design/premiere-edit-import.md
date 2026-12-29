---
orphan: true
---

# Design note: Premiere edit import (#11)

**Status: partially implemented — build steps 1–2 (render) landed; Premiere
import/placement (steps 3–5) still open.**

This note sketches a plan for the "export composited shots into the edit"
feature requested in issue #11, and lists the decisions needed before building
it. It is intentionally a *plan*, following the project's new-feature workflow:
agree the shape and the open questions first, then implement.

## Implemented so far (steps 1–2: resolve + render)

The first, independently testable slice is built in
`lizards_automation/edit_pipeline.py` (orchestration) and
`lizards_automation/adobe/edit_export.py` (the AE render bridge), with the
decisions below locked in:

- **"Ready for edit" trigger** — a new Notion **status value** (profile:
  `NotionFieldMap.edit_ready_status_prop` = `READY FOR EDIT`, value `Done`),
  read on scan and surfaced as `Shot.ready_for_edit` (answers Q1).
- **Main comp** — the comp inside the AE project's top-level
  `01_Animation` folder (profile: `ProjectProfile.ae_main_comp_folder`); when
  that folder holds several comps, the one whose name contains the shot code
  wins, else the first (answers Q2).
- **Render** — driven through After Effects' own render queue (this project's
  AE writes MP4 directly, so no AME hand-off), applying the configurable
  `ae_edit_output_module` H.264 template (answers Q3).
- **Output** — a versioned MP4 in the shot's `Exports/` folder, named
  `SH_<code>_V##.mp4` with the next free version (answers Q4).
- **Dry Run** — on by default: the orchestrator logs the plan and runs no AE
  scripting unless `dry_run=False` (answers Q9).

A GUI **Render for Edit** toolbar action (Lizards main window) runs the render
over the checked shots on a background worker, honouring Dry Run — the
render-only half of step 5. Not yet built: everything from "import into
Premiere" onward (steps 3–4) and the Premiere half of the GUI action. The
process stops at the rendered MP4.

## Goal

A new per-shot process, **separate** from the comp pipeline, that takes shots
marked *ready for edit* and, for each one:

1. opens the highest-version After Effects project for the shot,
2. renders its main comp to an MP4,
3. opens Premiere,
4. imports the MP4 into a footage bin, and
5. places it into the top sequence at the point marked with that shot's number
   — updating the edit in place on re-runs.

## Proposed shape

Mirror the existing per-shot pipeline's structure and safety model
(propose-then-apply, Dry Run default, idempotency, background worker):

- **Core bridges** (`animprod_core.dcc`): add Premiere import/insert
  ExtendScript alongside the existing After Effects/Photoshop helpers.
- **`lizards_automation/adobe/`**: `render_comp_to_mp4()`,
  `import_to_premiere()`, `place_at_marker()` (extend `premiere.py` or add
  `premiere_edit.py`).
- **`lizards_automation/edit_pipeline.py`**: orchestrates per shot, logging a
  dry-run plan and only acting when Dry Run is off — the same contract as
  `pipeline.py`.
- **`ProjectProfile`** additions: main-comp name pattern, MP4 output
  module/preset, export directory + naming, target sequence/track, and the
  Notion field that means "ready for edit".
- **GUI**: a new *Export to Edit* toolbar action that runs on the checked
  shots, reusing the configurable **Edit folder** added in #16.

This feature leans heavily on Premiere/AE scripting, whose stability is
discussed in the *Adobe versions & ExtendScript stability* docs page (added in
#14); the marker/track placement in particular depends on the undocumented QE
DOM, so it needs a feasibility spike (see questions 6–7).

## Open questions

Q1–Q4 and Q9 are **resolved** and built (see *Implemented so far*). The
remaining open questions all concern the Premiere import/placement steps:

1. ~~**"Ready for edit" source.**~~ **Resolved:** new status value `READY FOR
   EDIT = Done` (profile-configurable).
2. ~~**Which comp is "the main comp"?**~~ **Resolved:** the comp in the AE
   project's top-level `01_Animation` folder (code-matched, else first).
3. ~~**Render engine.**~~ **Resolved:** AE's own render queue writes the MP4
   directly (no AME), via a configurable H.264 output-module template.
4. ~~**MP4 location & naming.**~~ **Resolved:** `Exports/SH_<code>_V##.mp4`,
   next free version.
5. **Premiere target.** Is the destination the same highest-version "rough cut"
   `.prproj` in the Edit folder that #16 already opens? And does "highest
   sequence" mean the sequence whose name has the highest version, the
   top/first sequence in the panel, or the active one?
6. **Placement semantics.** "At the playhead marked with the corresponding shot
   number" — do the rough-cut sequences already contain **sequence markers**
   named/commented with each shot code? Should the clip be *inserted* (ripple),
   *overwrite* a placeholder already there, or *replace footage* on an existing
   clip? Which video track?
7. **Premiere scripting feasibility.** Import is straightforward
   (`app.project.importFiles`), but placing a clip on a specific track at a
   marker uses the fragile QE DOM. Do we accept that, or scope a UXP-based
   approach (Premiere's forward-looking scripting)? A short spike should confirm
   before committing to the placement step.
8. **Update vs. duplicate.** For "updating edits": if a shot's clip is already
   in the sequence, replace/relink it rather than add a second copy?
9. ~~**Dry Run.**~~ **Resolved:** the render orchestrator is dry-run by
   default and runs no AE scripting unless Dry Run is off.
10. **Batching & progress.** Multi-select like the comp pipeline; rendering can
    be slow, so run on the background worker with per-shot progress — agreed?
    (Deferred to the GUI step.)

## Suggested build order (once decided)

1. Resolve shot → highest `.aep` → main comp (questions 1, 2).
2. Render to MP4 (question 3, 4) — standalone, verifiable on one shot.
3. Import into Premiere footage bin (question 5) — standalone.
4. Placement spike + implementation (questions 6, 7, 8).
5. GUI action + queue + Dry Run wiring (questions 9, 10).

Each step is independently testable and could land as its own PR.
