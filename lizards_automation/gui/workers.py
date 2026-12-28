"""Background QThread workers so the GUI stays responsive."""

from __future__ import annotations

from pathlib import Path
from typing import List, Optional

from PySide6.QtCore import QThread, Signal

from ..app_config import AppConfig
from ..models import Shot
from ..notion import NotionClient, NotionError
from ..pipeline import PipelineResult, run_pipeline
from ..project_profile import DEFAULT_PROFILE
from ..scanner import scan_project


class ScanWorker(QThread):
    message = Signal(str)
    finished_ok = Signal(list, str)   # shots, notion_status_message

    def __init__(self, project_path: Path, config: AppConfig, parent=None):
        super().__init__(parent)
        self.project_path = project_path
        self.config = config

    def run(self):
        notion_index = {}
        notion_msg = "Notion: not queried (no token)."
        proj = self.config.active()
        token = proj.resolved_notion_token() if proj else ""
        if token:
            try:
                self.message.emit("Querying Notion…")
                client = NotionClient(token, proj.notion_database_id)
                notion_index = client.build_index()
                notion_msg = f"Notion: {len(notion_index)} shot(s) indexed."
                self.message.emit(notion_msg)
            except NotionError as e:
                notion_msg = f"Notion error: {e}"
                self.message.emit("WARN: " + notion_msg)
        else:
            self.message.emit("No Notion token — scanning filesystem only.")

        self.message.emit(f"Scanning {self.project_path}…")
        shots = scan_project(self.project_path, notion_index, DEFAULT_PROFILE)
        self.message.emit(f"Found {len(shots)} shot(s).")
        self.finished_ok.emit(shots, notion_msg)


class PipelineWorker(QThread):
    message = Signal(str)
    finished_ok = Signal(object)   # List[PipelineResult]

    def __init__(
        self,
        shots: List[Shot],
        project_root: Path,
        bg_library_path: Optional[Path],
        config: AppConfig,
        parent=None,
    ):
        super().__init__(parent)
        self.shots = shots
        self.project_root = project_root
        self.bg_library_path = bg_library_path
        self.config = config

    def run(self):
        results = []
        total = len(self.shots)
        proj = self.config.active()
        ae_template = proj.ae_template_path if proj else ""
        for i, shot in enumerate(self.shots, 1):
            if total > 1:
                self.message.emit(f"########## [{i}/{total}] {shot.display_name} ##########")
            results.append(
                run_pipeline(
                    shot,
                    project_root=self.project_root,
                    bg_library_path=self.bg_library_path,
                    ae_template_override=ae_template,
                    dry_run=self.config.dry_run,
                    profile=DEFAULT_PROFILE,
                    log=self.message.emit,
                    roto_enabled=proj.roto_enabled if proj else True,
                    bg_to_psd_enabled=proj.bg_to_psd_enabled if proj else True,
                    ae_assembly_enabled=proj.ae_assembly_enabled if proj else True,
                )
            )
        self.finished_ok.emit(results)
