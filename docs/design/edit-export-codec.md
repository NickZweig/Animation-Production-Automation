---
orphan: true
---

# Plan: choose export codec for edit render (#72)

Status: **plan + questions only.** No implementation until the questions
below are answered.

## Goal

Let the user pick the export codec — **MP4 (H.264)** or **ProRes 422** — when
rendering composited shots to the Premiere edit (GUI: "Render for Edit"). A
dropdown suffices. Use case: H.264 for lightweight *in-progress* exports,
ProRes 422 for *final* shot exports.

## Current behaviour (what changes)

Rendering is hardwired to a single H.264 output module and an `.mp4` container:

- `project_profile.py`:
  - `ae_edit_output_module = "H.264 - Match Render Settings - 15 Mbps"`
  - `edit_mp4_template = "SH_{code}_V{version:02d}.mp4"`
  - `edit_mp4_version_regex`
- `lizards_automation/adobe/edit_export.py`: `render_comp_to_mp4()` /
  `build_render_script()` apply `profile.ae_edit_output_module` and write to a
  fixed `.mp4` path. No codec parameter.
- `lizards_automation/gui/main_window.py`: `on_render_for_edit()` →
  `EditExportWorker(targets, edit_folder, self.config, self)` — no codec.
- `lizards_automation/edit_pipeline.run_edit_to_premiere()` orchestrates
  render → Premiere import.

## Proposed change

1. **Profile: a codec registry.** Replace the single H.264/mp4 fields with a
   mapping from codec id → (AE output-module name, filename template),
   defaulting to the two codecs, while keeping the existing field values as the
   H.264 entry for backward compatibility:
   - `h264` → output module `"mp4"` (see Q1),
     template `"SH_{code}_V{version:02d}.mp4"`
   - `prores422` → output module `"HQ"` (see Q1),
     template `"SH_{code}_V{version:02d}.mov"`
   - A `default_edit_codec` field (default `h264`).
2. **Render layer:** thread a `codec` argument through `render_comp_to_mp4` /
   `build_render_script`, selecting the output module and output path
   (extension) from the registry. ProRes writes a `.mov`.
3. **Pipeline:** `run_edit_to_premiere()` takes the chosen codec and passes it
   down. Premiere imports `.mov` and `.mp4` identically, so the import/placement
   layer is unchanged.
4. **GUI:** a codec dropdown in the toolbar next to "Render for Edit"
   (H.264 / ProRes 422), passed into `EditExportWorker`. Selection persisted in
   config so it survives between runs.
5. **Tests:** registry resolution, render-script output-module + extension per
   codec, GUI dropdown wiring; `ruff`/`mypy`/`pytest` green.

## Open questions

1. **Output-module preset names** — the render applies AE output-module
   *presets by name*. **Resolved (Nick, 2026-12-31):** the AE project has two
   presets — `"HQ"` (ProRes) and `"mp4"` (H.264). These replace the initial
   `"H.264 - Match Render Settings - 15 Mbps"` / `"Apple ProRes 422"`
   placeholders.
2. **Container/filename** — ProRes 422 is a `.mov`, so ProRes exports would be
   named `SH_{code}_V{version:02d}.mov` (same pattern, `.mov` extension). OK?
   (assuming: yes)
3. **Dropdown placement + persistence** — codec dropdown in the toolbar beside
   "Render for Edit", remembered in config between runs? (assuming: yes,
   toolbar + persisted)
4. **Default codec** — H.264 selected by default (in-progress is the common
   case), ProRes chosen explicitly for finals? (assuming: yes, default H.264)
5. **Scope of the choice** — the selected codec applies to the whole batch in
   one run (all checked shots), not per-shot? (assuming: yes, per-run/global)
6. **Config generalisation** — OK to replace the single `ae_edit_output_module`
   / `edit_mp4_template` fields with the codec registry above (existing values
   become the `h264` entry, so no behavioural change by default)? (assuming:
   yes)

Anything skipped takes the stated default.
