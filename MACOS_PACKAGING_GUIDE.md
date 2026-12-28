# Packaging a Python GUI App on macOS — Build Guide & Gotchas

How to make a Python (PySide/PyQt) desktop app launchable and shareable on
macOS, distilled from a working build. The dominant, non-obvious problem is
**macOS privacy protection (TCC)** blocking apps from `~/Desktop`. Drop into a
chat as context.

---

## 0. The launch options, ranked by reliability

1. **`run.sh`** (portable shell launcher) — always works from a terminal.
2. **`.command`** file — double-clickable in Finder; runs in **Terminal**, which
   already has file access. The dependable "one-click."
3. **`.app` bundle** — nicest (Dock icon, no Terminal) but hits the TCC wall
   below unless granted access.

### run.sh (bootstraps a venv on first launch)
```bash
#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"                      # portable: resolve own location
if [ ! -d ".venv" ]; then
  python3 -m venv .venv
  .venv/bin/python -m pip install -r requirements.txt
fi
exec .venv/bin/python -m your_package
```

---

## 1. THE big gotcha: the `~/Desktop` TCC block

If your project lives under `~/Desktop` (or `~/Documents` / `~/Downloads`), an
**unsigned `.app` launched from Finder is denied read access** to those folders.

- **Symptom:** double-clicking the app does *nothing* — no window, no error. A
  log (if you capture one) shows `Operation not permitted` when it tries to read
  its own files.
- **Why:** the app process (and anything it spawns — even `open`) inherits the
  block. A **Terminal**-run script is not blocked because Terminal already holds
  that TCC grant. That's the whole reason the `.command` works and the `.app`
  doesn't.

### Fixes (pick one)
- **Use the `.command`** — zero setup, works today. Best for demos.
- **Grant the `.app` Full Disk Access** — one-time: System Settings → Privacy &
  Security → Full Disk Access → **+** → add the `.app` → toggle on → reopen. Then
  the icon works cleanly (no Terminal). Ad-hoc sign the app (below) so the grant
  persists; re-adding is needed if you re-sign/modify it.
- **Move the project out of the protected folders** (e.g. `~/AppName/`) — then no
  TCC prompt at all. Only helps if the app doesn't *also* need to read files that
  remain under `~/Desktop`.

### Make the launcher fail loudly, not silently
Have the bundle's launcher try direct, then hand off to Terminal via an Apple
event, then show a dialog — so a blocked click explains itself:

```bash
if ( cd "$APP_DIR" && ./run.sh ) >> "$APP_DIR/launch.log" 2>&1; then exit 0; fi
if osascript -e "tell application \"Terminal\" to do script \"cd '$APP_DIR' && ./run.sh\"" \
             -e 'tell application "Terminal" to activate' >/dev/null 2>&1; then exit 0; fi
osascript -e 'display dialog "Can'\''t read files — grant Full Disk Access or use the .command." buttons {"OK"}'
```
(The Terminal hand-off triggers a one-time "control Terminal?" prompt; `open`
from inside the blocked app does NOT work — it's blocked too.)

---

## 2. Building a minimal `.app` by hand (no py2app needed)

```
Your App.app/
  Contents/
    Info.plist        # CFBundleExecutable=launcher, CFBundleIconFile=appicon, identifier, versions
    PkgInfo           # the 8 bytes: APPL????
    MacOS/launcher    # a chmod +x shell script (see §1)
    Resources/appicon.icns
```

Key `Info.plist` fields: `CFBundleName`, `CFBundleIdentifier`,
`CFBundleExecutable` (= `launcher`), `CFBundlePackageType` = `APPL`,
`CFBundleIconFile` = `appicon`, `NSHighResolutionCapable` = true.

**Make launchers portable** — resolve their own path, never hardcode a user's
absolute path (critical before sharing):
```bash
HERE="$(cd "$(dirname "$0")" && pwd)"
APP_DIR="$(cd "$HERE/../../.." && pwd)"   # .app/Contents/MacOS -> up 3 = folder holding the .app
```

---

## 3. Ad-hoc code signing

Sign the bundle so it has a stable identity (TCC grants stick; fewer Gatekeeper
complaints). **Re-sign after ANY change to bundle contents:**

```bash
codesign --force --sign - "Your App.app"      # "-" = ad-hoc
```

Files you create locally have **no `com.apple.quarantine`** xattr, so Gatekeeper
won't block them — but a bundle **downloaded** (e.g. from a shared zip) will, and
the recipient must right-click → **Open** the first time. Mention that when you
share.

---

## 4. Icon: PNG → iconset → icns

From a square PNG (ideally 1024×1024):

```bash
mkdir icon.iconset
sips -z 16 16     src.png --out icon.iconset/icon_16x16.png
sips -z 32 32     src.png --out icon.iconset/icon_16x16@2x.png
# … 32, 64, 128, 256, 256, 512, 512, 1024 for the standard names …
iconutil -c icns icon.iconset -o "Your App.app/Contents/Resources/appicon.icns"
```

Gotcha: **zsh does not word-split** unquoted variables, so a `for pair in "16
name" …; set -- $pair` loop silently breaks — write explicit commands or use
bash. Also set the icon **inside** the app so the Dock icon is consistent even
when launched from the `.command`:
```python
app.setWindowIcon(QIcon(str(Path(__file__).parent / "appicon.png")))
```
Refresh a stale Finder icon with `touch "Your App.app"` + `lsregister -f …`.

---

## 5. Sharing safely (zip for a friend)

- **Exclude:** `.venv/`, `__pycache__/`, `*.pyc`, `.DS_Store`, log files.
- **Confirm no secrets:** grep the tree for token prefixes; keep real config
  outside the project (e.g. `~/.yourapp/config.json`), ship only a
  `config.example.json` with placeholders.
- **Ship it runnable:** `run.sh` recreates the venv on the recipient's machine
  (needs their `python3` + internet once).
- Prefer `ditto`/`zip -y` and keep the folder structure so portable launchers
  still resolve. Add a short `SETUP.md` for a first-timer.

```bash
rsync -a --exclude '.venv/' --exclude '__pycache__/' --exclude '*.pyc' \
      --exclude '.DS_Store' --exclude 'launch.log' src/ stage/AppName/
( cd stage && zip -r -y -q AppName.zip AppName )
```

---

## 6. Checklist

- [ ] `run.sh` bootstraps `.venv`; `cd "$(dirname "$0")"` for portability.
- [ ] Provide a `.command` (reliable) alongside the `.app` (nice-to-have).
- [ ] Know the `~/Desktop` TCC block; document Full Disk Access as the icon fix.
- [ ] Launcher fails loudly (Terminal hand-off / dialog), never silently.
- [ ] Hand-built bundle: Info.plist + launcher + PkgInfo + icns.
- [ ] Portable launchers (resolve own path); ad-hoc sign; re-sign after changes.
- [ ] Icon via `sips`/`iconutil` (+ `setWindowIcon`); mind zsh word-splitting.
- [ ] Zip excludes venv/caches/logs; no secrets; include SETUP.md.
