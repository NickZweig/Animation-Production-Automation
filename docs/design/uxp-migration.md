---
orphan: true
---

# Investigation: migrate Adobe scripting to UXP (#70)

Status: **investigation / plan only.** No implementation in this PR.

Scopes the move from the current ExtendScript-over-AppleScript bridge to
Adobe's UXP platform for every Adobe interface in this project, while keeping
the legacy path for backward compatibility. Answers the four questions in #70:
scale of the refactor, steps, dependencies, and the maintenance plan. The
Premiere edit bridge (#62 / plan #68 / feature #11) is **phase 1** of this and
is specced separately in `premiere-uxp-bridge.md`; this note is the umbrella.

## Why migrate

- UXP is Adobe's preferred (and, for new scripting surfaces, increasingly the
  only) extensibility platform. ExtendScript is legacy.
- Premiere already forces the issue: Premiere 2026/2027 dropped the
  AppleScript `DoScriptFile` command ExtendScript relied on (#62) — the
  current Premiere bridge is non-functional on installed versions.
- After Effects 2026 **still** accepts `DoScriptFile`, so the AE path works
  today; migrating AE is lower urgency but inevitable.

## Current Adobe-scripting surface (what a migration touches)

All Adobe scripting goes through one module,
`animprod_core/dcc/extendscript.py`, which generates ExtendScript source in
Python (`write_script`), writes it to a temp `.jsx`, and runs it by telling the
host app — through `osascript` — to `DoScriptFile` it. Results come back via a
result file. Host runners: `run_photoshop`, `run_after_effects`,
`run_premiere`.

Interaction points by host:

| Host | Entry points | Callers | Status on installed versions |
| --- | --- | --- | --- |
| **Premiere** | `run_premiere` | `lizards_automation/adobe/premiere_edit.py` (import to bin, sequence placement, host probe — 3 call sites) | ❌ broken (no `DoScriptFile` on 2026/2027) |
| **After Effects** | `run_after_effects` | `animprod_core/dcc/adobe.py` (2), `lizards_automation/adobe/aftereffects.py`, `lizards_automation/adobe/edit_export.py` (edit render) | ✅ works on 2026 |
| **Photoshop** | `run_photoshop` | (no active caller found) | ✅ works (unused) |

Non-Adobe DCC bridges (`harmony.py`, `tvpaint.py`) are out of scope.

## The architectural shift

ExtendScript is invoked **from outside** the app (osascript → `DoScriptFile`),
runs **synchronously**, and returns a string. UXP is fundamentally different:

- **A UXP plugin runs *inside* the host app.** There is no `osascript`-style
  "run this file and give me the result" entry point. The Python app cannot
  call into a UXP plugin directly; it needs an **IPC bridge** between the
  Python process and the in-host plugin panel. Per #68/#69 the chosen
  transport is a **localhost socket** (the proven community pattern; a
  watched-file approach risks UXP's filesystem sandbox).
- **All UXP host APIs are async (Promise-based).** Scripts must `await` every
  call; unawaited calls return wrong results and can block the panel UI. This
  is a hard shift from synchronous ExtendScript — the whole plugin side is
  `async`/`await`, and the command/result protocol must model async
  completion (request id → eventual result/error), not a blocking return.
- **Known version gotchas** to design around: `app.project` returns undefined
  on Premiere 25.0+ with manifest v5 — the working access pattern
  (`getActiveProject()`, from Adobe's `3psample`) must be copied from the
  official samples rather than assumed from older docs.

The net effect: the migration is not a line-by-line port of `.jsx` to UXP JS.
It replaces the **invocation layer** (osascript/`DoScriptFile`) with a
bundled-plugin + socket-bridge layer, and rewrites each host script as async
UXP JS. The Python orchestration above the bridge (`edit_pipeline`, result
handling) is mostly reusable.

## Scale of the refactor

- **New:** one reusable bridge — a localhost socket server on the Python side
  (proposed `animprod_core/dcc/uxp/`) and a bundled UXP plugin per Adobe host
  (Premiere first, AE later), each a Node/UXP project with its own manifest and
  async JS command handlers.
- **Changed:** `premiere_edit.py`'s 3 call sites move from `run_premiere` to
  the bridge; `extendscript.py` stays for the legacy path.
- **Unchanged / reusable:** `edit_pipeline` orchestration, result-file/handshake
  semantics (adapted to socket messages), `apps.py` version resolution,
  `version_check.py`.
- Premiere is small in surface (3 call sites) but is the hard part because the
  bridge + async plugin + packaging are all new. AE is more call sites but can
  reuse the proven bridge once it exists.

## Dependencies

- **Node.js 18+** — to build/bundle the UXP plugins.
- **UXP Developer Tool (UDT)** — load/debug plugins during development.
- **`@adobe/premierepro`** TypeScript/JSDoc declarations (`adobe/premierepro-types`)
  — for type-checked plugin JS. (After Effects has its own, less mature, UXP
  typings — to be assessed in its phase.)
- **Adobe's `uxp-premiere-pro-samples`** (esp. the `premiere-api` / `3psample`
  panels) — reference for the async patterns and the version gotchas.
- **Plugin manifest permissions:** `network` (localhost socket) and, if the
  plugin ever launches the Python side, `launchProcess` (prompts for user
  consent).
- Python side: a socket server + a small JSON command protocol (stdlib only if
  possible; no heavy new runtime dep).

## Proposed phased plan

1. **Phase 1 — Premiere edit bridge (#62/#68/#11).** Build the socket bridge +
   bundled Premiere UXP plugin for the edit-export flow (import to bin,
   sequence build, overwrite at markers). Proves the socket + async-plugin +
   packaging pattern end-to-end. Duplication uses the fresh-build fallback
   (#69) until/unless `createCloneAction` is shown to execute on 2026.
2. **Phase 2 — generalise the bridge.** Lift the phase-1 socket server and
   plugin scaffold into a reusable `animprod_core/dcc/uxp/` + a per-host plugin
   template, with a capability selector that picks UXP-bridge vs ExtendScript
   per host+version.
3. **Phase 3 — remaining Premiere interactions** (if any beyond edit export).
4. **Phase 4 — After Effects.** Evaluate AE's UXP scripting maturity; port the
   AE interactions (render for edit, comp ops) to the bridge, or keep them on
   the still-working ExtendScript path if UXP coverage is insufficient.
5. **Phase 5 — deprecation policy** for the ExtendScript path once UXP covers
   every host in use.

## Legacy support

- Keep `extendscript.py` and its runners intact as the legacy path — it still
  works for AE (and Photoshop) on current versions.
- A **capability/strategy selector** chooses UXP-bridge vs ExtendScript per
  host and version (e.g. Premiere ≥ 2026 → UXP; AE → ExtendScript until its UXP
  phase lands). `apps.py`/`version_check.py` already resolve host versions.
- No breaking change to the Python orchestration APIs; the bridge is swapped in
  behind them.

## Future maintenance plan

- **Plugin bundling + versioning:** the UXP plugin(s) ship with the app; pin a
  host `minVersion` in each manifest; version the command protocol so the
  Python side and plugin can detect a mismatch.
- **Type safety:** type-check plugin JS against `@adobe/premierepro` typings in
  CI where feasible.
- **API churn:** Adobe's UXP APIs are young and shift between releases (cf. the
  `app.project` / manifest-v5 gotcha). Pin reference patterns to the official
  sample repo, keep a smoke-test panel, and re-verify on each new host major.
- **Legacy tests stay green:** keep the ExtendScript path covered by tests so
  the fallback doesn't rot.
- **Dev workflow:** document UDT load/debug; note that UDT watch mode reloads
  source but a `manifest.json` change needs an explicit Unload/Load.

## Open questions

1. Scope the first generalisation (phase 2) only after phase 1 ships, rather
   than designing the reusable layer up front? (assuming: yes — let phase 1
   inform the abstraction)
2. For After Effects, is keeping the working ExtendScript path indefinitely
   acceptable (migrate AE only if/when its UXP scripting is proven), rather
   than committing to an AE UXP port now? (assuming: yes)
3. Is Photoshop support actually used anywhere? If not, drop `run_photoshop`
   from the migration scope (and consider removing it). (assuming: unused —
   leave as legacy, don't migrate)
4. Should the bundled plugin be installed via UXP Developer Tool during dev and
   packaged as a `.ccx`/UXP package for distribution, or is dev-only loading
   enough for now? (assuming: dev-only loading for phase 1, packaging later)

## Relationship to existing issues

- **#70** (this): umbrella investigation / migration strategy.
- **#62**: decision to replace the Premiere scripting bridge (→ UXP).
- **#68**: phase-1 implementation plan (Premiere edit bridge, this note's
  `premiere-uxp-bridge.md`).
- **#11**: the user-facing edit-import feature that phase 1 unblocks.
