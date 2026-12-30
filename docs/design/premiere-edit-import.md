---
orphan: true
---

# Design note: Premiere edit import (#11)

**Status: feature implemented — render (steps 1–2), Premiere import (step 3),
timeline placement (step 4) and the GUI *Render for Edit* flow (step 5) all
landed. Remaining: verify the Premiere scripting calls (`DoScriptFile` + the
sequence-duplication call) against a real installed Premiere before the live
path is trusted.**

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
render-only half of step 5.

## Implemented so far (step 3: import into Premiere)

`lizards_automation/adobe/premiere_edit.py` imports a rendered edit MP4 into
the rough-cut Premiere project, orchestrated by `edit_pipeline.run_edit_import`
with the same dry-run-default, propose-then-apply contract as the render:

- **Scripting host** — Premiere is driven with ExtendScript through
  `animprod_core.dcc.extendscript.run_premiere` (AppleScript `DoScriptFile`,
  mirroring the AE bridge). Premiere's external scripting is less standardised
  than AE's, so the launch mechanism is isolated in one function and **must be
  verified against the installed Premiere** — if `DoScriptFile` is unavailable
  there, swap it for the `es.processFile` CLI or a BridgeTalk relay without
  touching callers or the JSX (answers Q7: ExtendScript CLI/BridgeTalk chosen
  over UXP).
- **Target** — the same highest-version "rough cut" `.prproj` in the edit
  folder that the *Open rough cut* action already finds (answers the project
  half of Q5).
- **Footage bin** — imported into a top-level bin named
  `ProjectProfile.premiere_footage_bin` (default `01_FOOTAGE`), created if
  missing; idempotent (a clip already in the bin with the same path is skipped).

## Implemented so far (step 4: timeline placement)

`premiere_edit.place_shots_in_sequence` + `edit_pipeline.run_edit_place`
duplicate the rough cut's top/reference sequence into a new versioned sequence
and overwrite each imported clip onto a video track at the sequence marker
whose **name equals the shot code**, with the same dry-run-default contract:

- **New sequence** — duplicates the top/first sequence (so it inherits the
  existing edit and its shot-code markers); the copy is named
  `<reference> <suffix> v##` with the next free version (profile
  `premiere_edit_sequence_suffix`, default `EDIT`). Building a fresh sequence
  each run means re-runs never clash (answers Q6's new-sequence + Q8).
- **Marker → clip** — matched by marker **name == shot code** (answers Q6's
  marker identity).
- **Placement** — `Track.overwriteClip` onto video track
  `premiere_edit_track_index` (0-based, default `0` == V1) at the marker's time
  (answers Q6's mode/track).

Caveat: duplicating a sequence has no single stable scripting call, so the
bridge probes `Sequence.clone()` then a QE-DOM fallback and reports which (if
any) worked — this, and the scripting host generally, **must be verified on the
installed Premiere**. The overwrite and marker lookup use documented API.

Not yet built: wiring import + placement into the GUI **Render for Edit**
action (step 5) — the render-only half exists; the Premiere half is still to
come.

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
5. ~~**Premiere target.**~~ **Resolved:** the same highest-version "rough cut"
   `.prproj` in the Edit folder that the *Open rough cut* action finds; the
   top/first sequence in the panel is the reference sequence.
6. ~~**Placement semantics (step 4).**~~ **Resolved & built:** each run
   **duplicates the top rough-cut sequence** (inheriting its edit and
   shot-code markers) into a new versioned sequence; clips are matched to
   markers by **marker name == shot code** and **overwritten onto V1**
   (`premiere_edit_track_index`, 0-based).
7. ~~**Premiere scripting feasibility.**~~ **Resolved:** drive Premiere with
   ExtendScript (CLI / BridgeTalk-style external execution) rather than a UXP
   plugin. Import (`importFiles`) is done; the launch mechanism is isolated in
   `run_premiere` and needs verifying on the real app. Timeline placement will
   still rely on the fragile QE DOM — a short spike should confirm the
   marker/overwrite calls before committing.
8. ~~**Update vs. duplicate.**~~ **Resolved:** sidestepped by Q6's decision to
   build a **new sequence each run**, so there is no in-place clip to
   replace/relink.
9. ~~**Dry Run.**~~ **Resolved:** the render orchestrator is dry-run by
   default and runs no AE scripting unless Dry Run is off.
10. **Batching & progress.** Multi-select like the comp pipeline; rendering can
    be slow, so run on the background worker with per-shot progress — agreed?
    (Deferred to the GUI step.)

## Suggested build order

1. ~~Resolve shot → highest `.aep` → main comp (questions 1, 2).~~ **Done.**
2. ~~Render to MP4 (question 3, 4) — standalone, verifiable on one shot.~~
   **Done.**
3. ~~Import into Premiere footage bin (question 5).~~ **Done.**
4. ~~Placement: duplicate top sequence, overwrite at shot-code markers
   (question 6).~~ **Done** (this PR).
5. ~~GUI action + queue + Dry Run wiring (questions 9, 10).~~ **Done.** The
   *Render for Edit* action now runs the full flow — render → import → place —
   over the checked shots on the background worker with per-shot progress
   (Q10: multi-select + background worker), via
   `edit_pipeline.run_edit_to_premiere`. Dry Run still gates all Adobe
   scripting. **Pending:** the ExtendScript Premiere host (`DoScriptFile`) and
   the sequence-duplication call still need verifying on a real Premiere
   install before the live path can be trusted.

Each step is independently testable and could land as its own PR.
