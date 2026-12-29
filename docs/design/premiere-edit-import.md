---
orphan: true
---

# Design note: Premiere edit import (#11)

**Status: proposal / open for discussion — not yet implemented.**

This note sketches a plan for the "export composited shots into the edit"
feature requested in issue #11, and lists the decisions needed before building
it. It is intentionally a *plan*, following the project's new-feature workflow:
agree the shape and the open questions first, then implement.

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

## Open questions (need answers before building)

1. **"Ready for edit" source.** A new Notion status value (e.g. `READY FOR
   EDIT = Done`) or a new column? What is the exact field name and value?
2. **Which comp is "the main comp"?** By name convention (a comp named after
   `SH_<code>`), the project's only top-level comp, or a profile-configured
   name/regex?
3. **Render engine — the crux.** Modern AE cannot write H.264/MP4 straight from
   its own render queue; it hands off to **Adobe Media Encoder (AME)**. Options:
   - `aerender` CLI with a lossless intermediate, then AME watch-folder/CLI to
     MP4 (headless, scriptable, but two steps);
   - AE scripting → `app.project.renderQueue` for an intermediate, or the AME
     scripting bridge (`BridgeTalk` to AME) for direct MP4.
   Which codec/preset is wanted for the edit (H.264 MP4 — what resolution /
   bitrate / preset name)?
4. **MP4 location & naming.** Where does the render go (e.g. an `Exports/`
   folder, or beside the `.aep` in `5_Composite`), and what filename/versioning
   (`SH_<code>_V##.mp4`)?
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
9. **Dry Run.** Confirm the whole process honours Dry Run (plan-only), like the
   comp pipeline.
10. **Batching & progress.** Multi-select like the comp pipeline; rendering can
    be slow, so run on the background worker with per-shot progress — agreed?

## Suggested build order (once decided)

1. Resolve shot → highest `.aep` → main comp (questions 1, 2).
2. Render to MP4 (question 3, 4) — standalone, verifiable on one shot.
3. Import into Premiere footage bin (question 5) — standalone.
4. Placement spike + implementation (questions 6, 7, 8).
5. GUI action + queue + Dry Run wiring (questions 9, 10).

Each step is independently testable and could land as its own PR.
