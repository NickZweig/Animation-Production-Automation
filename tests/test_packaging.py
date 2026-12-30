"""Regression tests for the project's packaging metadata (issue #47).

The dependency *source of truth* is ``requirements.txt`` (runtime) and
``requirements-dev.txt`` (development); the ``[project]`` tables in
``pyproject.toml`` mirror them so the repo is an installable distribution.
These tests fail if the two ever drift apart, and confirm that the three
importable packages are discoverable by the configured build backend.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import List, Optional, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
PYPROJECT = REPO_ROOT / "pyproject.toml"
EXPECTED_PACKAGES = {"animprod_core", "lizards_automation", "prod_manager"}


def _parse_requirements(path: Path) -> List[str]:
    """Read a ``requirements`` file into a list of requirement specifiers.

    Blank lines and ``#`` comment lines are ignored; surrounding whitespace is
    stripped from each kept line.

    Parameters
    ----------
    path : pathlib.Path
        The requirements file to read.

    Returns
    -------
    list of str
        The requirement specifiers (e.g. ``"PySide6>=6.6"``) in file order.
    """
    specs: List[str] = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        specs.append(line)
    return specs


def _toml_or_none(text: str) -> Optional[dict]:
    """Parse TOML text with a real parser when one is importable.

    Prefers the standard-library :mod:`tomllib` (Python 3.11+), then the
    third-party ``tomli`` backport. Returns ``None`` when neither is available
    so callers can fall back to :func:`_array_items`.

    Parameters
    ----------
    text : str
        The TOML document to parse.

    Returns
    -------
    dict or None
        The parsed document, or ``None`` if no TOML parser is installed.
    """
    try:
        import tomllib  # type: ignore[import-not-found]
    except ModuleNotFoundError:
        try:
            import tomli as tomllib  # type: ignore[no-redef]
        except ModuleNotFoundError:
            return None
    return tomllib.loads(text)


def _array_items(text: str, key: str) -> List[str]:
    """Extract the quoted strings of a multi-line TOML array by its key.

    A minimal fallback used only when no TOML parser is installed. It matches a
    ``<key> = [ ... ]`` block (the array spanning one or more lines) and returns
    every double-quoted item inside it.

    Parameters
    ----------
    text : str
        The pyproject.toml contents.
    key : str
        The array key to find, e.g. ``"dependencies"`` or ``"dev"``.

    Returns
    -------
    list of str
        The quoted items of the array, in order.

    Raises
    ------
    AssertionError
        If the key's array cannot be located.
    """
    match = re.search(rf"(?m)^\s*{re.escape(key)}\s*=\s*\[(.*?)\]", text, re.DOTALL)
    assert match is not None, f"could not find array '{key}' in pyproject.toml"
    return re.findall(r'"([^"]+)"', match.group(1))


def _project_dependencies() -> Tuple[List[str], List[str]]:
    """Return the runtime and dev dependency lists from ``[project]``.

    Uses a real TOML parser when available, falling back to
    :func:`_array_items` otherwise so the test runs without extra packages on
    Python versions lacking :mod:`tomllib`.

    Returns
    -------
    tuple of (list of str, list of str)
        ``(runtime, dev)`` dependency specifiers from ``pyproject.toml``.
    """
    text = PYPROJECT.read_text(encoding="utf-8")
    data = _toml_or_none(text)
    if data is not None:
        project = data["project"]
        runtime = list(project["dependencies"])
        dev = list(project["optional-dependencies"]["dev"])
        return runtime, dev
    return _array_items(text, "dependencies"), _array_items(text, "dev")


def _include_patterns() -> List[str]:
    """Return the ``[tool.setuptools.packages.find].include`` patterns.

    Returns
    -------
    list of str
        The include glob patterns configured for package discovery.
    """
    text = PYPROJECT.read_text(encoding="utf-8")
    data = _toml_or_none(text)
    if data is not None:
        return list(data["tool"]["setuptools"]["packages"]["find"]["include"])
    return _array_items(text, "include")


def test_runtime_dependencies_match_requirements() -> None:
    """``[project].dependencies`` mirrors ``requirements.txt`` exactly."""
    runtime, _ = _project_dependencies()
    assert set(runtime) == set(_parse_requirements(REPO_ROOT / "requirements.txt"))


def test_dev_dependencies_match_requirements_dev() -> None:
    """``optional-dependencies.dev`` mirrors ``requirements-dev.txt`` exactly."""
    _, dev = _project_dependencies()
    assert set(dev) == set(_parse_requirements(REPO_ROOT / "requirements-dev.txt"))


def test_configured_packages_are_discoverable() -> None:
    """Each project package exists on disk and matches an include pattern.

    Validates the packaging config without importing ``setuptools`` (which is
    not installed on every CI runner, e.g. Python 3.12): every expected package
    must have an ``__init__.py`` and be matched by one of the configured
    ``[tool.setuptools.packages.find].include`` glob patterns.
    """
    import fnmatch

    patterns = _include_patterns()
    for pkg in EXPECTED_PACKAGES:
        assert (REPO_ROOT / pkg / "__init__.py").is_file(), f"not a package: {pkg}"
        assert any(fnmatch.fnmatch(pkg, pat) for pat in patterns), (
            f"{pkg} not matched by include patterns {patterns}"
        )
