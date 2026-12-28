# Installation & setup

## What you need

- **macOS** with **Python 3.9+** (`python3 --version` to check — macOS usually
  ships with it).
- An **internet connection** for the very first launch (it downloads two Python
  packages — PySide6 and requests — into a local `.venv/`).
- *Only to actually drive the creative apps:* **Adobe Photoshop 2026** and
  **After Effects 2026**. You do not need these just to open the apps and look
  around.

## Running the apps

Each app has three launch routes, most reliable first.

### Lizards Automation

| Route | How | Notes |
| --- | --- | --- |
| Shell | `./run.sh` | Always works; creates `.venv/` on first run. |
| One-click | double-click **`Launch Lizards Automation.command`** | Opens a small Terminal window; keep it open while you work. |
| App bundle | **`Lizards Automation.app`** | Dock icon, no Terminal. See the privacy note below. |

To run the module directly once the environment exists:

```bash
.venv/bin/python -m lizards_automation
```

### Production Manager

| Route | How |
| --- | --- |
| Shell | `./run_prod_manager.sh` |
| One-click | double-click **`Launch Production Manager.command`** |
| App bundle | **`Production Manager.app`** |

Production Manager also has a full command line — see
{doc}`user-guide/production-manager`.

## The `~/Desktop` privacy block

If the project lives under `~/Desktop`, macOS privacy-protects that location. An
unsigned `.app` launched from Finder is denied read access there and would
otherwise fail **silently**. The bundle launchers are written to fail *loudly*
instead (direct run → Terminal fallback → explanatory dialog).

To make an app icon work cleanly: **System Settings → Privacy & Security → Full
Disk Access → `+` → add the `.app` → toggle on → reopen.** The bundles are
ad-hoc signed so the grant sticks; re-sign after changing anything inside them.
The `.command` launchers avoid this entirely because Terminal already holds the
file-access grant.

## First-time configuration (Lizards Automation)

1. **Open Project…** → select the project root. Shots are auto-located under the
   configured shots subpath.
2. **Set BG Library…** → select the background-stills folder.
3. **Settings…** → paste your Notion integration token and click *Test Notion
   connection*. The token is stored locally at
   `~/.lizards_automation/config.json` (chmod 600) — never in source. Setting
   `NOTION_TOKEN` in the environment overrides the file.
4. **Scan / Refresh** → lists all shots with derived state and their Notion BG
   assignment.
5. **Tick** one or more shots and **Run Checked / Selected**.

**Dry run is ON by default** — the pipeline only logs what it would do and never
touches Photoshop/After Effects until you turn Dry Run off (and even then a live
run asks you to confirm first).

See {doc}`integrations/notion` for the token, sharing and schema details.
