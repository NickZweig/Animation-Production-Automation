"""Locally persisted application state.

This is the ONLY persisted state in the app. There is no shot database.
Persisted between launches:

- the list of projects (each: name, paths, Notion token + database id,
  AE template, and which pipeline stages are enabled)
- which project is active
- the global dry-run flag

Stored at ``~/.lizards_automation/config.json``. A project's Notion token may
also be supplied via the ``NOTION_TOKEN`` environment variable, which takes
precedence.

Older single-project config files are migrated automatically into one project
named "Lizards" on first load.
"""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import List, Optional

CONFIG_DIR = Path.home() / ".lizards_automation"
CONFIG_PATH = CONFIG_DIR / "config.json"

# Known Lizards Notion database (used when migrating the old config).
DEFAULT_NOTION_DATABASE_ID = "3b3f4e0aab348034a6b7d4fee366882e"


@dataclass
class Project:
    """One project: its paths, Notion credentials, and enabled stages.

    Conventions (folder layout, naming, AE bins, Notion columns) are shared
    across projects via the single ProjectProfile — only the values below vary.
    """

    name: str
    project_path: str = ""
    bg_library_path: str = ""
    # The edit folder (e.g. 02_EDIT) holding the rough-cut Premiere project.
    # Usually a sibling of the shots folder, so it is configured explicitly.
    edit_folder_path: str = ""
    notion_token: str = ""
    notion_database_id: str = ""
    # Empty => derive the AE template from the project profile / project root.
    ae_template_path: str = ""
    # Per-project pipeline stages (e.g. a project may skip Photoshop roto).
    roto_enabled: bool = True
    bg_to_psd_enabled: bool = True
    ae_assembly_enabled: bool = True

    def resolved_notion_token(self) -> str:
        """Env var wins over the stored per-project token."""
        return os.environ.get("NOTION_TOKEN", "").strip() or self.notion_token.strip()

    def has_notion_token(self) -> bool:
        """Whether a Notion token is available (env or stored)."""
        return bool(self.resolved_notion_token())


@dataclass
class AppConfig:
    """All persisted app state: the projects, the active one, and dry-run."""

    projects: List[Project] = field(default_factory=list)
    active_project: str = ""   # name of the active project
    # When True the pipeline only logs what it would do (no Adobe scripting).
    dry_run: bool = True
    # Selected edit-export codec id (key of ProjectProfile.edit_codecs).
    # Empty means "follow the profile default"; the GUI remembers the choice.
    edit_codec: str = ""

    # ----- active project --------------------------------------------------
    def active(self) -> Optional[Project]:
        """Return the active project (or the first, or ``None`` if none)."""
        for p in self.projects:
            if p.name == self.active_project:
                return p
        return self.projects[0] if self.projects else None

    def set_active(self, name: str) -> None:
        """Make the project named *name* active, if it exists."""
        if any(p.name == name for p in self.projects):
            self.active_project = name

    def add_project(self, project: Project) -> None:
        """Add *project*, making it active if there was no active project."""
        self.projects.append(project)
        if not self.active_project:
            self.active_project = project.name

    def remove_project(self, name: str) -> None:
        """Remove the project named *name*, reselecting an active one if needed."""
        self.projects = [p for p in self.projects if p.name != name]
        if self.active_project == name:
            self.active_project = self.projects[0].name if self.projects else ""

    # ----- persistence -----------------------------------------------------
    @classmethod
    def load(cls) -> "AppConfig":
        """Load the config, migrating the legacy single-project schema if needed."""
        if not CONFIG_PATH.exists():
            return cls()
        try:
            data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return cls()

        # Migrate the old single-project schema into one "Lizards" project.
        if "projects" not in data and (
            "last_project_path" in data or "notion_token" in data
        ):
            proj = Project(
                name="Lizards",
                project_path=data.get("last_project_path") or "",
                bg_library_path=data.get("last_bg_library_path") or "",
                notion_token=data.get("notion_token") or "",
                notion_database_id=data.get("notion_database_id") or DEFAULT_NOTION_DATABASE_ID,
                ae_template_path=data.get("ae_template_path") or "",
            )
            return cls(projects=[proj], active_project="Lizards",
                       dry_run=data.get("dry_run", True),
                       edit_codec=data.get("edit_codec", ""))

        fields = Project.__dataclass_fields__
        projects = [
            Project(**{k: v for k, v in pd.items() if k in fields})
            for pd in data.get("projects", [])
        ]
        return cls(
            projects=projects,
            active_project=data.get("active_project", ""),
            dry_run=data.get("dry_run", True),
            edit_codec=data.get("edit_codec", ""),
        )

    def save(self) -> None:
        """Write the config to disk as JSON, chmod 600 (it holds tokens)."""
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        CONFIG_PATH.write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")
        # Tokens are secrets; keep the file owner-only.
        try:
            os.chmod(CONFIG_PATH, 0o600)
        except OSError:
            pass
