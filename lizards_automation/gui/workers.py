"""Background QThread workers so the GUI stays responsive."""

from __future__ import annotations

from pathlib import Path
from typing import List, Optional

from PySide6.QtCore import QThread, Signal

from ..app_config import AppConfig
from ..edit_pipeline import run_edit_to_premiere
from ..models import Shot
from ..notion import NotionClient, NotionError
from ..pipeline import run_pipeline
from ..project_profile import DEFAULT_PROFILE
from ..scanner import scan_project


class ScanWorker(QThread):
    """Scan the project (and optionally Notion) off the UI thread."""

    message = Signal(str)
    finished_ok = Signal(list, str)   # shots, notion_status_message

    def __init__(self, project_path: Path, config: AppConfig, parent=None):
        """Store the project path and config to scan when ``run`` is called."""
        super().__init__(parent)
        self.project_path = project_path
        self.config = config

    def run(self):
        """Query Notion (if a token is set), scan the project, and emit results."""
        notion_index = {}
        notion_msg = "Notion: not queried (no token)."
        proj = self.config.active()
        token = proj.resolved_notion_token() if proj else ""
        if proj and token:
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
    """Run the per-shot pipeline over a list of shots off the UI thread."""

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
        """Store the shots and settings to process when ``run`` is called."""
        super().__init__(parent)
        self.shots = shots
        self.project_root = project_root
        self.bg_library_path = bg_library_path
        self.config = config

    def run(self):
        """Run the pipeline for each shot and emit the collected results."""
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


class EditExportWorker(QThread):
    """Run the full edit-export flow for a batch of shots off the UI thread.

    Runs issue #11's edit-export process over a list of shots -- render each
    shot's MP4, import the rendered MP4s into the rough-cut Premiere project,
    then place them onto a duplicated sequence -- honouring the Dry Run setting,
    and emits the combined :class:`~lizards_automation.edit_pipeline.EditRunSummary`.
    """

    message = Signal(str)
    finished_ok = Signal(object)   # EditRunSummary

    def __init__(
        self,
        shots: List[Shot],
        edit_folder: Optional[Path],
        config: AppConfig,
        parent=None,
        *,
        codec: Optional[str] = None,
    ):
        """Store the shots, edit folder and settings to use when ``run`` is called.

        Parameters
        ----------
        shots : list of Shot
            The shots to render for the edit.
        edit_folder : Path or None
            The project's edit folder holding the rough-cut project; ``None``
            skips the Premiere import/placement steps.
        config : AppConfig
            Supplies the Dry Run flag.
        parent : QObject, optional
            Owning Qt object.
        codec : str or None, optional
            Codec id selecting the export codec; ``None`` uses the default.
        """
        super().__init__(parent)
        self.shots = shots
        self.edit_folder = edit_folder
        self.config = config
        self.codec = codec

    def run(self):
        """Render, import and place each shot, then emit the combined summary."""
        summary = run_edit_to_premiere(
            self.shots,
            self.edit_folder,
            dry_run=self.config.dry_run,
            profile=DEFAULT_PROFILE,
            log=self.message.emit,
            codec=self.codec,
        )
        self.finished_ok.emit(summary)
