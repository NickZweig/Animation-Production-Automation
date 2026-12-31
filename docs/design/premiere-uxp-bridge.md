---
orphan: true
---

# Design note: UXP-based Premiere scripting bridge (#62)

**Status: plan — not yet implemented.** Opened as a plan-first draft PR per the
project's new-feature workflow: agree the approach and answer the open questions
before any implementation begins.

## Why

The edit-export feature (#11) drives Premiere through
`animprod_core.dcc.extendscript.run_premiere`, which sends an ExtendScript
`.jsx` to Premiere via the AppleScript `DoScriptFile` command. Live
verification against the installed Premiere showed that **Adobe Premiere Pro
2026 and 2027 no longer expose `DoScript` / `DoScriptFile`** — AppleScript
raises terminology errors (`-2740` / `-2741`) at compile time, meaning the
command is simply not in those versions' dictionaries. Only Premiere 2025
(v25) still had it, and that release is not available to this project.

For contrast, **After Effects 2026 still accepts `DoScriptFile`**, so only the
Premiere half of the feature is affected. BridgeTalk and the ExtendScript
Toolkit CLI are also unavailable on modern Premiere (both are built on the
ExtendScript engine, which has been removed). The durable scripting path on
current Premiere is **UXP**.

## Scope

Replace only the Premiere transport. **Unaffected:**

- The After Effects render half (`run_after_effects`, still works on AE 2026).
- The orchestration in `lizards_automation/edit_pipeline.py`
  (`run_edit_export`, `run_edit_import`, `run_edit_place`,
  `run_edit_to_premiere`) and its result objects.
- The command → result-file handshake contract.

**Replaced:** `run_premiere` (AppleScript `DoScriptFile`) and the three
Premiere `.jsx` scripts (import, placement, host probe), reimplemented against
Premiere's UXP `premierepro` scripting API.

## Proposed approach

A small **bundled UXP plugin** ("Lizards Edit Bridge") that runs inside
Premiere and performs the same operations the current JSX does:

- import an MP4 into the configured footage bin (idempotent),
- duplicate the top / reference sequence into a versioned edit sequence,
- overwrite each imported clip onto the configured track at the marker whose
  name equals the shot code.

Python drives it via **local IPC**, preserving today's command → result-file
pattern so the callers in `premiere_edit.py` change as little as possible:

1. Python writes a command descriptor (JSON) to a known temp path and ensures
   Premiere (with the plugin) is running.
2. The plugin executes the request through the UXP `premierepro` API.
3. The plugin writes a result file; Python reads it — the same handshake the
   ExtendScript bridge used, so only the transport inside `run_premiere`'s
   replacement changes.

## IPC transport options

a. **Watched command / result files** — simplest, no network ports, mirrors
   the current result-file handshake. The plugin watches a temp path.
   *Recommended.*
b. **localhost WebSocket / HTTP server in the plugin** — more responsive, but
   needs a port and a small server embedded in the plugin.

## Open questions (need a maintainer answer before building)

1. Target is Premiere Pro **2026** (confirmed installed) — correct, and must
   2027 also work? (assuming: 2026 is primary, keep 2027 compatible)
2. IPC transport — watched files (a) or a localhost socket (b)? (assuming:
   watched files, for parity with the existing handshake)
3. Plugin install/distribution — acceptable to install a custom UXP plugin on
   the edit machine (bundled in this repo, loaded via the UXP Developer Tool
   during development, packaged as a `.ccx` later)? (assuming: yes)
4. Activation — the plugin must be loaded/enabled for commands to be handled;
   acceptable to require its panel be open, or should Python try to activate
   it? (assuming: require it enabled, and document that)
5. API coverage — Premiere 2026's UXP `premierepro` API must support importing
   into a named bin, duplicating a sequence, and overwrite-inserting a clip at
   a time/marker. This is to be verified as the first implementation step.
   (assuming: verify up front and flag any gap before committing to the design)
6. Interim — until the UXP bridge lands, the Premiere import/placement live
   path is non-functional on 2026/2027 (AE render still works; "Open rough
   cut" still works, as it uses `open -a`, not scripting). Acceptable?
   (assuming: yes)

## UXP `premierepro` API coverage (verified 2026-12-30)

Checked against Adobe's UXP Premiere reference and developer-forum reports.
The three operations map to UXP as follows:

- **Import into a bin** — *supported.* `Project.importFiles(filePaths,
  suppressUI, targetBin)` (since Premiere 25.6) imports into a target bin (a
  `ProjectItem` with `type === 2`; cast via `FolderItem.cast`, or make one
  with `createBin`). Caveat: it returns only a boolean, not the new
  `ProjectItem` — to get a handle, snapshot `rootItem.getItems()` before/after
  and diff, or use `findItemsMatchingMediaPath()` (which also gives the
  idempotency check "already imported?").
- **Overwrite a clip at a marker** — *supported.*
  `SequenceEditor.createOverwriteItemAction(projectItem, time,
  videoTrackIndex, audioTrackIndex)` built with `TickTime.createWithSeconds`,
  executed inside `project.executeTransaction` / `executeProjectTransaction`.
  Marker lookup: `Markers.getMarkers(sequence)` (static, since 25.6) →
  `.getMarkers()` → `Marker[]`; find the one whose name equals the shot code
  and use its time.
- **Duplicate the rough-cut sequence** — ⚠️ **RISK.**
  `Sequence.createCloneAction()` exists, but developer reports say there is no
  documented/working way to *execute* the returned Action (`dispatchEvent`
  throws "Illegal Parameter type" on 25.6.4). This is the same fragile
  operation the ExtendScript path hedged (`clone()` vs the QE fallback). If
  cloning can't be executed on 2026, the fallback is to **build the edit
  sequence fresh** (e.g. `project.createSequenceFromMedia`) and re-create the
  needed markers/structure, rather than duplicating the rough cut.

### Transport caveat (revisits Q2)

UXP's filesystem access is sandboxed (arbitrary paths need a persisted token),
so a plugin **watching an external temp file** may be constrained. The proven
community pattern is a **localhost WebSocket / HTTP bridge** (the panel
connects to a local server). UXP network access and `launchProcess` are both
permission-gated in `manifest.json`, and launching an external process prompts
the user for consent. This argues for a localhost socket over watched files.

### New open questions (from the verification)

7. **Sequence duplication** — if `createCloneAction` can't be executed on
   2026, is building the edit sequence fresh (`createSequenceFromMedia` +
   re-created markers) acceptable instead of cloning the rough cut? (assuming:
   yes — fall back to a fresh sequence if clone is unusable)
8. **Transport (revisits Q2)** — given UXP's FS sandbox, use a **localhost
   socket** bridge (the proven community pattern) instead of watched files?
   (assuming: yes — localhost socket)

## Phase-1 implementation decisions (2026-12-31)

Maintainers have un-tabled this PR to begin phase-1 (Nick, 2026-12-31). The
answers to the open questions, consolidated:

- **Target:** Premiere Pro **2026 only**. The earlier 2027-compatibility goal
  is dropped (Q1).
- **Sequence duplication:** build the edit sequence **fresh**
  (`createSequenceFromMedia` + re-created markers); do not depend on
  `createCloneAction` being executable (Q7).
- **Transport:** localhost socket, not watched files (Q2 / Q8, Rodot).

### Transport role — a finding that refines "localhost socket"

Implementing "localhost socket" surfaced a constraint worth pinning before any
plugin code is written: **UXP cannot host a listening socket.** Its networking
surface is outbound only — `WebSocket` (client), `fetch`, `XMLHttpRequest`.
There is no API for a plugin to `listen()` / accept inbound connections. So the
server must live on the **Python** side and the **plugin connects out to it as
a client** (which also matches the community pattern "the panel connects to a
local server"). That leaves two concrete shapes, both "a localhost socket":

a. **Python-hosted WebSocket server, plugin is a `WebSocket` client.**
   Bidirectional and responsive, but a WebSocket *server* is not in the Python
   stdlib — it needs a dependency (e.g. `websockets`), which this project has so
   far avoided (stdlib + PySide6 only).
b. **Python-hosted HTTP server (stdlib `http.server`), plugin long-polls.**
   Plugin does `GET /command` (blocks until one is queued or a timeout),
   executes it via `premierepro`, then `POST /result`. Zero new dependencies;
   the request/response contract maps cleanly onto today's command → result
   handshake. **Recommended.**

**Open decision for maintainers:** (a) add a WebSocket dependency, or (b)
stdlib HTTP long-poll with no new dependency? Recommendation: **(b)**. The
Python protocol layer (command/result JSON, the pluggable transport seam in
`premiere_edit.py`, keeping the AppleScript path as selectable legacy) is
identical either way and can be built first; only the concrete transport impl
and the plugin's connect call depend on this choice.

### Live-verification gate (Q5)

The `premierepro` API calls in the plugin (`importFiles`, the overwrite action,
marker lookup, fresh-sequence creation) can only be verified against Premiere
2026 running with the plugin loaded via the UXP Developer Tool — i.e. on the
edit machine, by a maintainer. Until that pass, the plugin's op handlers stay
flagged as unverified and the PR stays a draft.

## Explicitly not doing

- Reinstalling Premiere 2025 (not available to this project).
- BridgeTalk / ExtendScript Toolkit CLI (removed from modern Premiere).

## Links

- #62 — the bridge-replacement decision this note implements.
- #11 — parent edit-export feature.
- The existing *Premiere edit import* design note documents the current
  (now-broken on 2026/2027) `DoScriptFile` bridge and the JSX logic to be
  reimplemented.
