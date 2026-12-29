---
orphan: true
---

# Design note: proper Python packaging + first-time setup (#47)

**Status: plan — awaiting maintainer answers before implementation.**

Issue #47 asks for "proper python installation setup with a pyproject.toml
file", and for the executables to perform a **first-time setup** that installs
the dependencies *and the package* when the project is not already set up.
Following the repo's new-feature workflow, this note proposes the shape and
lists the decisions needed before any code is written.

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

1. **Build backend** — happy with **setuptools** (the conservative default,
   no new tooling), or do you prefer `hatchling` / `flit`?
2. **Editable install** — is `pip install -e .` the intended "first-time
   setup" (keeps the checkout editable, matches the current `.venv` flow), or
   do you want a regular (non-editable) install?
3. **Console entry points** — add `lizards-automation` / `production-manager`
   console commands? If so, confirm the command names. (The apps currently run
   as `python -m <pkg>`; entry points need a `main()` in each package's
   `__main__`/`__init__` — I'll add those if wanted.)
4. **requirements*.txt** — keep them (as the source of truth, with pyproject
   referencing them) or move the source of truth into `pyproject.toml` and
   leave the `requirements*.txt` as generated pointers? Either way `README.md`
   and `SETUP.md` get updated to match.
5. **Package name & version** — any preferred distribution `name` (e.g.
   `animation-production-automation`) and starting `version` (e.g. `0.1.0`)?

Once these are answered I'll implement on this branch and mark the PR ready.
