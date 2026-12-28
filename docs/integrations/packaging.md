# macOS packaging & distribution

The apps ship as a plain folder with portable launchers — no installer. This
page covers how they are launched, the privacy block, and how to hand a copy to
someone else.

## Launchers

- **`run.sh` / `run_prod_manager.sh`** — bootstrap a local `.venv/` (PySide6 +
  requests) on first run, then launch the module. Always reliable from a shell.
- **`.command` files** — double-clickable in Finder; run via Terminal, which
  already holds the file-access grant the project needs. The dependable
  one-click route.
- **`.app` bundles** — a proper Dock icon and no Terminal window. Hand-built:
  `Info.plist`, `PkgInfo`, a `MacOS/` launcher, and an `.icns` in `Resources/`.

## The `~/Desktop` privacy block

macOS privacy-protects `~/Desktop` (and other locations). An unsigned `.app`
launched from Finder is denied read access there and would fail **silently**.
The bundle launchers are written so this cannot happen quietly: they try to run
directly, fall back to asking Terminal (via an Apple event, since `open` is
blocked too) to run the app, and if both fail put up a dialog explaining the
fix.

Clean fix: **System Settings → Privacy & Security → Full Disk Access → `+` →
add the `.app` → toggle on → reopen.** The bundles are ad-hoc signed
(`codesign --force --sign -`) so the grant sticks; **re-sign after changing
anything inside a bundle**, because any content change invalidates the
signature, and re-add it to Full Disk Access if you do.

## App icons

The two apps use deliberately different icons (the same lizard on an amber vs.
blue ground) so they are distinguishable in the Dock. Source art is converted to
`.icns` with `sips` + `iconutil`.

## Sharing a copy

```bash
./package.sh LizardsAutomation
```

This:

- stages both apps minus `.venv/`, `__pycache__/`, `*.pyc`, `.DS_Store` and
  logs,
- **aborts if anything that looks like a real Notion token is in the tree**,
- re-signs the `.app` bundles (any content change invalidates the signature),
- zips with `-y` so the portable launchers still resolve.

Config lives **outside** the project (`~/.lizards_automation/`,
`~/.animprod/`), so nothing shipped contains a token; the `*.example.json`
files show the shape with a placeholder.

The recipient needs `python3` and one internet connection for the first launch,
and must **right-click → Open** a downloaded `.app` the first time, since a
downloaded bundle carries a quarantine flag.
