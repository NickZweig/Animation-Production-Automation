---
orphan: true
---

# Design note: proper Python packaging + first-time setup (#47)

**Status: implemented, pending one decision.** The `[project]` table, editable
first-time install, docs and a sync regression test are in place (4 of the 5
questions are answered). The PR stays a **draft** until the console-entry-point
question (Q3) is answered — that is the only piece not yet built.

Issue #47 asks for "proper python installation setup with a pyproject.toml
file", and for the executables to perform a **first-time setup** that installs
the dependencies *and the package* when the project is not already set up.
Following the repo's new-feature workflow, this note proposed the shape and the
decisions; those are recorded below.

## Implemented

- **`[build-system]`** — `setuptools>=68` with `setuptools.build_meta` (Q1).
- **`[project]`** — `name = "animation-production-automation"`,
  `version = "0.1.0"`, `requires-python = ">=3.9"`, `readme = "README.md"`
  (Q5), with `dependencies` mirroring `requirements.txt` and
  `optional-dependencies.dev` mirroring `requirements-dev.txt` (Q4 — the
  requirements files stay the source of truth).
- **Package discovery** — `[tool.setuptools.packages.find]` includes
  `animprod_core*`, `lizards_automation*`, `prod_manager*` (the `.app` bundles,
  `TEST/`, `docs/`, `tests/` are excluded).
- **Launchers** — `run.sh` / `run_prod_manager.sh` first-time setup now runs
  `pip install -e .` instead of `pip install -r requirements.txt`, installing
  the dependencies *and* the packages in one step (Q2, editable) — the #47 ask.
- **Docs** — `README.md` / `SETUP.md` updated to the `pip install -e .` /
  `pip install -e ".[dev]"` flow, noting the requirements files remain canonical.
- **Test** — `tests/test_packaging.py` asserts the `[project]` runtime and dev
  dependencies stay in sync with the requirements files and that the configured
  include patterns discover the three packages.

**Not yet built (pending Q3):** console entry points. Once the names are
confirmed I'll add `main()` entry points and mark the PR ready.

## Where we are today

- `pyproject.toml` exists but holds **tooling config only** (ruff, mypy,
  pytest) — there is no `[project]` table, so the three packages
  (`animprod_core`, `lizards_automation`, `prod_manager`) are not installable
  and are imported only via `pythonpath = ["."]`.
- Runtime deps live in `requirements.txt` (`PySide6`, `requests`); dev deps in
  `requirements-dev.txt` (`pytest`, `ruff`, `mypy`).
- The apps launch through `run.sh` / `run_prod_manager.sh` (and the
  double-clickable `.command` files), which **first-time-create a `.venv`**,
  `pip install -r requirements.txt`, then run `python -m lizards_automation` /
  `python -m prod_manager gui`. So a first-time-setup step already exists — it
  just installs requirements rather than the package.

## Proposed shape

1. **Add a `[project]` table to `pyproject.toml`** making the repo an
   installable distribution:
   - `name`, `version`, `requires-python = ">=3.9"`, `readme`, and
     `dependencies = ["PySide6>=6.6", "requests>=2.31"]` (sourced from the
     current `requirements.txt`).
   - `[project.optional-dependencies]` `dev = ["pytest>=8", "ruff>=0.6",
     "mypy>=1.8"]` (from `requirements-dev.txt`).
   - A build backend (proposed: **setuptools**) and explicit package discovery
     for the three packages.
   - Console entry points so the apps can be launched as commands after
     install, e.g. `lizards-automation` → `lizards_automation.__main__:main`
     and `production-manager` → `prod_manager.__main__:main` (pending Q3).
2. **Switch the launchers' first-time setup to install the package**: replace
   `pip install -r requirements.txt` with `pip install -e .` (editable, so the
   checkout stays the source of truth), which installs the dependencies *and*
   the package in one step — satisfying the issue. The `.command` /
   double-click flow is otherwise unchanged.
3. **Keep the `requirements*.txt` files** as thin pointers (or regenerate them)
   so existing instructions in `README.md` / `SETUP.md` keep working, or update
   those docs to the `pip install -e .[dev]` flow (pending Q4).
4. **Tests**: add a regression test that parses `pyproject.toml` and asserts the
   `[project]` metadata, dependencies and entry points stay in sync with the
   requirements files, so they can't silently drift. `pytest`'s existing
   `pythonpath = ["."]` keeps working whether or not the package is installed.

Everything stays within the existing code-style rules (PEP 8 / 99-col, numpy
docstrings, type hints, no user-specific paths).

## Questions for the maintainers

1. ~~**Build backend**~~ **Resolved:** `setuptools` (the conservative default,
   no new tooling).
2. ~~**Editable install**~~ **Resolved:** `pip install -e .` — editable, keeps
   the checkout as the source of truth and matches the current `.venv` flow.
3. **Console entry points** — add `lizards-automation` / `production-manager`
   console commands? If so, confirm the command names. (The apps currently run
   as `python -m <pkg>`; entry points need a `main()` in each package's
   `__main__`/`__init__` — I'll add those if wanted.) **Open — deferred to
   @Rodot-.** This is the only remaining decision; the PR stays a draft until
   it is answered.
4. ~~**requirements*.txt**~~ **Resolved:** keep `requirements.txt` /
   `requirements-dev.txt` as the source of truth; `pyproject.toml` mirrors them
   and a regression test guards against drift.
5. ~~**Package name & version**~~ **Resolved:** `animation-production-automation`
   at `0.1.0`.

Four of five are answered and built. Once Q3 (entry points) is answered I'll
add the entry points and mark the PR ready for review.
