"""animprod_core -- the headless core of the animation production toolkit.

This package is importable as a standalone library with **no GUI dependency**
(nothing here imports PySide6), so it can be used programmatically to scan a
project, build a plan, and apply or undo it.

The curated names below are the stable public surface. The typical flow:

>>> from animprod_core import scan_project, apply_plan, DEFAULT_PROFILE
>>> from animprod_core import register_file_executors, ExecutorRegistry
>>> scan = scan_project("/path/to/project", DEFAULT_PROFILE)   # doctest: +SKIP

Plans are built by the rule sets in :mod:`prod_manager.rules`; the high-level
:class:`prod_manager.service.ProdManager` (see its ``open`` constructor) ties
scan -> plan -> apply together. Either way the propose-then-apply contract
holds: :func:`apply_plan` changes nothing unless called with ``dry_run=False``.
"""

from __future__ import annotations

from .fsops import register_file_executors, undo_journal
from .naming import build_name, next_version, parse_name
from .plan import (
    KIND_COPY,
    KIND_MKDIR,
    KIND_MOVE,
    KIND_NOTION_SET,
    KIND_RENAME,
    RISK_CAUTION,
    RISK_DESTRUCTIVE,
    RISK_SAFE,
    Action,
    ApplyReport,
    ExecutorRegistry,
    Plan,
    apply_plan,
)
from .profiles import DEFAULT_PROFILE, PROFILES, ProductionProfile
from .scan import ProjectScan, scan_project

__all__ = [
    # scanning
    "scan_project",
    "ProjectScan",
    # planning / applying
    "Plan",
    "Action",
    "ApplyReport",
    "apply_plan",
    "ExecutorRegistry",
    "register_file_executors",
    "undo_journal",
    # action kinds / risk tiers
    "KIND_MKDIR",
    "KIND_MOVE",
    "KIND_RENAME",
    "KIND_COPY",
    "KIND_NOTION_SET",
    "RISK_SAFE",
    "RISK_CAUTION",
    "RISK_DESTRUCTIVE",
    # naming helpers
    "parse_name",
    "build_name",
    "next_version",
    # profiles
    "ProductionProfile",
    "DEFAULT_PROFILE",
    "PROFILES",
]
