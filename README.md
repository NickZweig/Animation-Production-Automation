# Animation Production Automation

> Notion- and filesystem-driven automation for a 2D animation pipeline — scaffold
> and organise shot folders, and drive Photoshop & After Effects per shot — with
> **no shot database** and a strict *propose-then-apply* safety model.

[![Docs](https://github.com/NickZweig/Animation-Production-Automation/actions/workflows/docs.yml/badge.svg)](https://github.com/NickZweig/Animation-Production-Automation/actions/workflows/docs.yml)
[![Documentation](https://img.shields.io/badge/docs-ReadTheDocs%20style-8ca1af)](https://nickzweig.github.io/Animation-Production-Automation/)
[![Python](https://img.shields.io/badge/python-3.9%2B-3776ab)](https://www.python.org/)
[![Platform](https://img.shields.io/badge/platform-macOS-000000)](https://www.apple.com/macos/)
[![Code style: ruff](https://img.shields.io/badge/lint-ruff-261230)](https://docs.astral.sh/ruff/)

Two macOS desktop apps (Python + PySide6) that remove the repetitive clicking
from animation post-production on *Lizards*. The **only sources of truth are
Notion (read-only) and the filesystem** — there is no separate shot database to
keep in sync. Everything the tools can change, they first show you as a plan;
nothing is written, launched, or posted without your go-ahead.

---

## Highlights

- 🗂️ **Production Manager** — turns the Notion tracker into shot folders
  (CREATE), tidies and renames stray files to the naming convention (ORGANISE),
  and reports tracker-vs-disk drift (UPDATE). GUI **and** CLI.
- 🎬 **Lizards Automation** — runs the per-shot creative pipeline: Photoshop
  rotoscoping (true vector masks) and After Effects comp assembly, reading BG
  assignments from Notion.
- 🛡️ **Propose-then-apply everywhere** — a dry-run plan by default; a real run
  needs an explicit `--yes` (CLI) or an un-ticked Dry Run (GUI), and every
  applied run writes an **undo journal**.
- 🔢 **Version-agnostic Adobe resolution** — finds the newest installed
  Photoshop / After Effects / Premiere automatically, and flags when an installed
  release is newer than the code was tested against.
- 🎞️ **Open the edit** — jump straight to the highest-version "rough cut"
  `.prproj` in the project's Edit folder, in Premiere.
- 🧩 **One shared core** — naming, scanning, planning, Adobe/ExtendScript
  bridges and Notion access live in `animprod_core`, reused by both apps.

## Quick start

```bash
git clone https://github.com/NickZweig/Animation-Production-Automation.git
cd Animation-Production-Automation
./run.sh                 # Lizards Automation (creates .venv, installs deps, launches)
./run_prod_manager.sh    # Production Manager
```

On macOS you can also double-click **`Launch Lizards Automation.command`** or
**`Launch Production Manager.command`** (keep the small Terminal window open
while you work). Polished `.app` bundles are provided too; see
[SETUP.md](SETUP.md) for the one-time Desktop-access prompt they trigger.

**Notion token** — paste your integration token in the app (Production Manager:
*Settings*; Lizards: *Manage Projects*), or set `NOTION_TOKEN` in your
environment. It is stored locally (`chmod 600`), never in source.

> **Dry Run is ON by default.** Both tools only *describe* what they would do
> until you turn it off / pass `--yes`.

## Production Manager (CLI)

The GUI is a thin shell over a scriptable core:

```bash
python -m prod_manager status                 # every shot: tracker status + files on disk
python -m prod_manager plan create             # what CREATE would do (changes nothing)
python -m prod_manager apply organise --yes    # ORGANISE for real (writes an undo journal)
python -m prod_manager undo <journal>          # reverse a previous run
python -m prod_manager notion-doctor           # diagnose token / sharing / database-id issues
python -m prod_manager apps                     # report which creative apps are installed
python -m prod_manager gui                      # or just launch the window
```

Phases are `create`, `organise`, `update`, or `all`; scope a run with
`--shot <code>` (repeatable) and add `--seed` to also lay down template files.

## Lizards Automation — per-shot pipeline

For each shot you queue (Notion `READY FOR COMP = Done`), the pipeline:

1. **Skips** the shot if an `.aep` already exists in `5_Composite` (idempotent).
2. **Reads Notion** — BG assignment, animated-BG flag, and status.
3. **Roto** — per asset subfolder: a new PSD with every frame as its own layer,
   runs the roto action on each (true vector mask), saves `<asset>.psd`.
4. **BG → PSD** — resolves the assigned BG in the library, saves `<BG>.psd`
   (reused if present; skipped for animated BGs).
5. **AE assembly** — opens the template `.aep` and imports the BG PSD, roto PSDs
   and reference media into the right bins.
6. **Saves** `SH_<code>.aep` into `5_Composite`.

See [the pipeline docs](https://nickzweig.github.io/Animation-Production-Automation/)
for the full bin layout and the Adobe/ExtendScript bridge details.

## Configuration

All project-specific values — naming patterns, subfolder names, AE bin paths,
version regexes, Adobe app/action names, filename templates — live in a single
`ProjectProfile` (`lizards_automation/project_profile.py`), isolated so another
project can be added without touching app logic. Per-machine settings (project
root, Notion token/database, BG library, Edit folder) are stored locally —
Lizards under `~/.lizards_automation/config.json`, Production Manager under
`~/.animprod/` — with the token file `chmod 600` and never committed.

## Project layout

| Path | What it is |
|---|---|
| `animprod_core/` | Shared core: naming, scan, plan, profiles, `dcc/` (apps + ExtendScript), `notion`, `fsops`, `config` |
| `lizards_automation/` | Lizards GUI, Adobe bridges, per-shot pipeline, project profile |
| `prod_manager/` | Production Manager GUI, CLI, rules (create/organise/update/sync), service, state |
| `docs/` | Sphinx documentation (published to GitHub Pages) |
| `selftest.py` | Self-contained test suite (runs in a temp folder; no Notion/Adobe needed) |

## Development

```bash
pip install -e ".[dev]"           # editable project + runtime & dev deps
ruff check .                      # lint (config in pyproject.toml)
python selftest.py                # fast, hermetic test suite
```

`requirements.txt` / `requirements-dev.txt` remain the dependency source of
truth; `pyproject.toml` mirrors them (a regression test keeps the two in sync).

Code style is PEP 8 with a 99-character line limit and numpy-style docstrings.
See [SETUP.md](SETUP.md) for the full developer setup and the
[documentation site](https://nickzweig.github.io/Animation-Production-Automation/)
for the architecture and integration guides.

## Documentation

Full docs — architecture, Notion and Adobe integrations, packaging — are
published at
**<https://nickzweig.github.io/Animation-Production-Automation/>**.
