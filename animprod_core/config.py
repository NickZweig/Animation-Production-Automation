"""Locally persisted settings, shared by every app built on the core.

Each app gets its own file under ``~/.animprod/<app_id>.json`` (chmod 600,
since it holds the Notion token). On first run the loader will seed itself
from the original app's ``~/.lizards_automation/config.json`` so the token and
paths don't have to be entered twice.

``NOTION_TOKEN`` in the environment always wins over the stored value.
"""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Dict, Optional

CONFIG_DIR = Path.home() / ".animprod"
LEGACY_CONFIG_PATH = Path.home() / ".lizards_automation" / "config.json"

DEFAULT_NOTION_DATABASE_ID = "3b3f4e0aab348034a6b7d4fee366882e"


@dataclass
class CoreConfig:
    """Persisted settings for one app: project root, Notion access and dry-run."""

    app_id: str = "prod_manager"
    profile_name: str = "Lizards"
    project_root: str = ""              # the production root (02_LIZARDS)
    notion_token: str = ""
    notion_database_id: str = DEFAULT_NOTION_DATABASE_ID
    # Nothing is ever applied while this is True; the apply path must be an
    # explicit user choice, per run.
    dry_run: bool = True
    # Notion properties this app is permitted to write. Empty list = none.
    notion_write_allowlist: list = field(
        default_factory=lambda: ["LAYOUT", "ROUGH", "CLEAN", "PAINT", "AE_COMP", "BG_ROUGH"]
    )
    extra: Dict[str, str] = field(default_factory=dict)

    # ----- paths ----------------------------------------------------------
    @classmethod
    def path_for(cls, app_id: str) -> Path:
        """Return the on-disk config path for *app_id*."""
        return CONFIG_DIR / f"{app_id}.json"

    @property
    def path(self) -> Path:
        """Path to this config's own JSON file."""
        return self.path_for(self.app_id)

    # ----- token ----------------------------------------------------------
    def resolved_notion_token(self) -> str:
        """Return the effective token: ``NOTION_TOKEN`` env var, else the stored one."""
        return os.environ.get("NOTION_TOKEN", "").strip() or self.notion_token.strip()

    def has_notion_token(self) -> bool:
        """Whether any Notion token is available (env or stored)."""
        return bool(self.resolved_notion_token())

    # ----- persistence ----------------------------------------------------
    @classmethod
    def load(cls, app_id: str = "prod_manager") -> "CoreConfig":
        """Load *app_id*'s config, seeding from the legacy file on first run.

        Parameters
        ----------
        app_id : str, optional
            Which app's config file to read.

        Returns
        -------
        CoreConfig
            The stored settings, or defaults if no file exists yet.
        """
        path = cls.path_for(app_id)
        data: Dict = {}
        if path.exists():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError):
                data = {}
        elif LEGACY_CONFIG_PATH.exists():
            data = _seed_from_legacy()
        known = {f: data[f] for f in cls.__dataclass_fields__ if f in data}
        known["app_id"] = app_id
        return cls(**known)

    def save(self) -> None:
        """Write the config to disk as JSON, chmod 600 (it holds the token)."""
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")
        try:
            os.chmod(self.path, 0o600)      # the token is a secret
        except OSError:
            pass

    # ----- derived --------------------------------------------------------
    def project_root_path(self) -> Optional[Path]:
        """The production root as an expanded ``Path``, or ``None`` if unset."""
        return Path(self.project_root).expanduser() if self.project_root else None

    def journal_dir(self) -> Path:
        """Directory where this app's apply/undo journals are written."""
        return CONFIG_DIR / "journals" / self.app_id


def _seed_from_legacy() -> Dict:
    """Reuse the first app's token/paths on first run."""
    try:
        legacy = json.loads(LEGACY_CONFIG_PATH.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}
    seeded: Dict = {
        "notion_token": legacy.get("notion_token", ""),
        "notion_database_id": legacy.get("notion_database_id", DEFAULT_NOTION_DATABASE_ID),
    }
    # The old app stored the SHOTS folder; the production root is two levels up
    # (…/02_LIZARDS/01_ANIMATION/LIZARDS_SHOTS -> …/02_LIZARDS).
    shots = legacy.get("last_project_path") or ""
    if shots:
        candidate = Path(shots)
        for _ in range(2):
            if candidate.name and candidate.parent != candidate:
                candidate = candidate.parent
        seeded["project_root"] = str(candidate)
    return seeded
