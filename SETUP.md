# Lizards Automation — Quick Start

A small macOS desktop app (Python + PySide6) that automates two post-production
steps for the short film *Lizards*: Photoshop rotoscoping and After Effects
compositing assembly. This page is the 2-minute version — see `README.md` for
the full details.

## What you need

- **macOS** with **Python 3.9+** (`python3 --version` to check — macOS usually
  ships with it).
- An **internet connection** for the very first launch (it downloads two Python
  packages into a local folder).
- *Only for actually driving the apps:* **Adobe Photoshop 2026** and
  **After Effects 2026**. You do **not** need these just to open the app and
  look around.

## Run it

**Easiest:** double-click **`Launch Lizards Automation.command`**.
A small Terminal window opens and the app launches. Keep that window open while
you use the app (closing it quits the app).

**Or** from a terminal, inside this folder:

```bash
./run.sh
```

The first launch creates a local virtual environment (`.venv/`) and installs
the project with `pip install -e .` — an editable install that pulls in the
runtime dependencies (PySide6 + requests) *and* the packages themselves. This
takes a minute. Every launch after that is instant.

There's also a **`Lizards Automation.app`** bundle (nicer icon, no Terminal).
Because it isn't from the App Store, macOS may block it the first time —
**right-click → Open**, then confirm. The `.command` avoids that prompt.

## What you'll see

The window opens with a shot browser, a file browser, and a log panel. Without
the *Lizards* project files it won't have shots to list — that's expected. It's
built for one specific project; pointing it at that project (Open Project…) and
adding a Notion token (Settings…) is what makes it do real work.

**Safe by default:** it starts in **Dry Run** mode — it only *logs* what it
would do and never touches Photoshop/After Effects until you turn Dry Run off in
Settings (and even then a live run asks you to confirm first).

## Poking at the build

- `lizards_automation/` — the Python package. Good entry points:
  - `__main__.py` — app entry
  - `gui/main_window.py` — the PySide6 UI
  - `pipeline.py` — the per-shot orchestration
  - `adobe/` — the Photoshop/After Effects ExtendScript bridges
  - `project_profile.py` — all project-specific config in one place
- `README.md` — full architecture, the Notion schema mapping, and the design
  decisions behind it.

Nothing here phones home; there are no secrets in this folder (the app's Notion
token, if any, lives in `~/.lizards_automation/` on the original machine, not in
this package).

## Linting & tests

Development tools live in `requirements-dev.txt` (the source of truth, mirrored
by the `dev` extra in `pyproject.toml`). Either of these installs them:

```bash
pip install -r requirements-dev.txt   # dev tools only
pip install -e ".[dev]"               # editable project + dev tools
```

Code style follows PEP 8 with a 99-character line limit, enforced by
[ruff](https://docs.astral.sh/ruff/) (configured in `pyproject.toml`):

```bash
ruff check .              # report style issues
ruff check . --fix        # auto-fix the fixable ones
```

Tests run with [pytest](https://docs.pytest.org/) (suite under `tests/`):

```bash
pytest                    # or: python selftest.py
```

CI will also run both on pull requests.
