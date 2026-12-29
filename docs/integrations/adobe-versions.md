# Adobe versions & ExtendScript stability

How often does the Adobe scripting surface this app depends on actually change
between yearly releases? Short answer: **the parts this app uses are stable and
mostly additive year to year**, but ExtendScript as a whole is on a slow,
long-announced path toward replacement by UXP. This page records what we found
so maintenance expectations are realistic, and gives a checklist to run when a
new Adobe version ships (see also the installed-version detector described in
the "detect a newer installed version" issue).

## Bottom line

- **Additive, not breaking, most years.** After Effects adds scripting methods
  in most releases and rarely removes or changes existing ones. The
  community-maintained *After Effects Scripting Guide* changelog shows the
  pattern: recent releases added things like `AVLayer.setTrackMatte()` (24.6),
  a `GuideOptions`-based guide API and `app.restart()` (25.4), and a
  `ThreeDModelLayer` type for 3D layers — all **additions**.
- **Photoshop ExtendScript is deprecated-in-principle but still supported.**
  Adobe's own guidance is that ExtendScript will eventually be retired in favour
  of UXP, but there is **no announced end-of-life date** and "no need to rush"
  converting existing automation. UXP plugins/scripts reach general
  availability around Adobe MAX 2026.
- **Breaking changes are rare and usually flagged.** When they happen they tend
  to surface first in beta builds (e.g. a `TextDocument` behaviour change that
  Adobe stated was meant for a single beta build), which is why pinning to a
  tested release and testing before upgrading matters.

## What this app actually touches

The pipeline does **not** use the whole ExtendScript DOM — it drives Adobe
through a deliberately small surface, which is the stable part:

| Surface | Used for | Stability |
|---|---|---|
| AppleScript `do javascript` (via `osascript`) | running a `.jsx` string in Photoshop | Interface has been stable for many years; independent of the CEP→UXP changes. |
| AppleScript `DoScript` / `DoScriptFile` | running a `.jsx` file in After Effects | Long-standing; the `-609 "connection invalid"` cold-launch quirk is handled by polling. |
| `app.version` | version probe | Stable; the string format (`"24.x"`, `"25.x"`, …) is reliable for "which release is this". |
| `app.doAction(name, set)` | running a saved Photoshop action | Stable; depends on the user's installed action set, not the app version. |
| AE project/import/footage APIs (`app.project`, `importFile`, `rootFolder.items`, `AVLayer`) | opening a template, importing into bins, saving | Core project/import API is long-stable; AE *adds* to it rather than changing it. |

Because these are the "classic" automation entry points (and the AppleScript
bridge in particular is separate from the CEP/UXP extension story), a new yearly
Adobe release is **unlikely** to break this app. The realistic risks are:

1. the installed app **name/path** changing (handled — see
   [Which version it targets](adobe.md)); and
2. a one-off behaviour change in a specific method we rely on (rare, usually
   beta-flagged).

## What to check when a new Adobe version ships

1. **Launch/scripting still works.** Run a dry-run pipeline, then a single live
   roto and a single live AE assembly against the new version.
2. **`app.version` probe** returns a sensible string (used by the
   version-agnostic resolver and the installed-version detector).
3. **Saved Photoshop action** (`app.doAction`) still runs — action sets can need
   re-importing after a major upgrade.
4. **AE import/footage** behaviour unchanged (PSDs import as merged footage into
   the right bins; project saves to `5_Composite`).
5. **Skim the changelog/release notes** for any *removed* or *changed* (not just
   added) scripting method among the surfaces above. If something we use
   changed, open an issue.
6. **Watch beta notes** for breaking changes before they reach the stable
   release.

If a release does require code changes for compatibility, that is exactly the
signal the installed-version detector is meant to raise.

## Sources

- [After Effects Scripting Guide — changelog](https://ae-scripting.docsforadobe.dev/introduction/changelog/)
- [Adobe: What's new in After Effects](https://helpx.adobe.com/after-effects/release-note.html)
- [UXP for ExtendScript Developers](https://developer.adobe.com/uxp/migration-center/uxp-for-extendscript-devs/)
- [Photoshop UXP — Legacy Extensibility](https://developer.adobe.com/photoshop/uxp/guides/legacy-extensibility)
- [CEP to UXP Technical Migration Guide](https://developer.adobe.com/uxp/migration-center/uxp-for-cep-devs/technical-migration-guide/)
