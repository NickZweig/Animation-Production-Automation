"""Sphinx configuration for the Animation Production Automation documentation.

Builds a ReadTheDocs-styled HTML site with narrative guides plus an
auto-generated API reference. Heavy GUI/runtime dependencies are mocked so the
site builds in CI without installing PySide6 or network libraries.
"""

from __future__ import annotations

import os
import sys
from datetime import date

# Make the project packages importable for autodoc (repo root is one level up).
sys.path.insert(0, os.path.abspath(".."))

# -- Project information -----------------------------------------------------

project = "Animation Production Automation"
author = "Nick Zweig"
copyright = f"{date.today().year}, {author}"

# -- General configuration ---------------------------------------------------

extensions = [
    "sphinx.ext.autodoc",
    "sphinx.ext.autosummary",
    "sphinx.ext.napoleon",
    "sphinx.ext.viewcode",
    "sphinx.ext.intersphinx",
    "myst_parser",
]

# Narrative pages are Markdown (MyST); API stubs are reStructuredText.
source_suffix = {
    ".rst": "restructuredtext",
    ".md": "markdown",
}

templates_path = ["_templates"]
exclude_patterns = ["_build", "Thumbs.db", ".DS_Store"]

# -- Autodoc / autosummary ---------------------------------------------------

autosummary_generate = True
autodoc_default_options = {
    "members": True,
    "undoc-members": True,
    "show-inheritance": True,
}
# Document docstrings without importing heavy or platform-specific deps.
autodoc_mock_imports = ["PySide6", "requests"]

# The code style mandates numpy-style docstrings.
napoleon_numpy_docstring = True
napoleon_google_docstring = False

intersphinx_mapping = {"python": ("https://docs.python.org/3", None)}

# -- HTML output -------------------------------------------------------------

html_theme = "sphinx_rtd_theme"
html_static_path = ["_static"]
html_title = project
