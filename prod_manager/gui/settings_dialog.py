"""Settings: project folder, Notion credentials, and the write allowlist."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)

from animprod_core.config import CoreConfig
from animprod_core.notion import NotionClient, NotionError
from animprod_core.profiles import ProductionProfile


class SettingsDialog(QDialog):
    """Modal dialog for editing the project root and Notion credentials."""

    def __init__(self, config: CoreConfig, profile: ProductionProfile, parent=None):
        """Build the settings form, pre-filled from *config*."""
        super().__init__(parent)
        self.setWindowTitle("Settings")
        self.setMinimumWidth(620)
        self.config = config
        self.profile = profile

        layout = QVBoxLayout(self)
        form = QFormLayout()

        self.project_edit = QLineEdit(config.project_root)
        self.project_edit.setToolTip("The production root folder this app scans and organises.")
        browse = QPushButton("Browse...")
        browse.setToolTip("Pick the production root folder.")
        browse.clicked.connect(self._browse)
        row = QHBoxLayout()
        row.addWidget(self.project_edit)
        row.addWidget(browse)
        form.addRow("Production root", row)

        self.token_edit = QLineEdit(config.notion_token)
        self.token_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.token_edit.setPlaceholderText("secret_... (stored locally, chmod 600)")
        self.token_edit.setToolTip(
            "Your Notion integration token. Stored locally (chmod 600), never in source.")
        form.addRow("Notion token", self.token_edit)

        self.db_edit = QLineEdit(config.notion_database_id)
        self.db_edit.setPlaceholderText("Database id or a pasted Notion URL")
        self.db_edit.setToolTip("The tracker database: paste its id or full Notion URL.")
        form.addRow("Notion database", self.db_edit)

        test = QPushButton("Test Notion connection")
        test.setToolTip("Check the token and database id reach the tracker.")
        test.clicked.connect(self._test)
        form.addRow("", test)
        layout.addLayout(form)

        writes = QGroupBox("Tracker columns this app may write")
        writes_layout = QVBoxLayout(writes)
        writes_layout.addWidget(QLabel(
            "Unticked columns can never be written, even if a rule proposes it."
        ))
        self.prop_boxes = {}
        for stage in profile.stages:
            if not stage.derive_from_disk or not stage.evidence_ext:
                continue
            box = QCheckBox(f"{stage.notion_prop}  ({stage.label})")
            box.setChecked(stage.notion_prop in config.notion_write_allowlist)
            self.prop_boxes[stage.notion_prop] = box
            writes_layout.addWidget(box)
        layout.addWidget(writes)

        self.dry_run_box = QCheckBox(
            "Dry run by default (Apply always asks before doing anything real)"
        )
        self.dry_run_box.setToolTip(
            "Start each session in dry-run so plans only preview. You still confirm "
            "every real Apply regardless.")
        self.dry_run_box.setChecked(config.dry_run)
        layout.addWidget(self.dry_run_box)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _browse(self) -> None:
        """Pick the production root folder and put it in the project field."""
        start = self.project_edit.text() or str(Path.home())
        chosen = QFileDialog.getExistingDirectory(self, "Select the production root", start)
        if chosen:
            self.project_edit.setText(chosen)

    def _test(self) -> None:
        """Test the entered Notion credentials and show the result in a dialog."""
        try:
            client = NotionClient(
                self.token_edit.text().strip() or self.config.resolved_notion_token(),
                self.db_edit.text().strip(),
            )
            message = client.test_connection()
        except NotionError as exc:
            QMessageBox.warning(self, "Notion", str(exc))
            return
        QMessageBox.information(self, "Notion", message)

    def apply_to_config(self) -> CoreConfig:
        """Write the form values back into the config, save it, and return it."""
        self.config.project_root = self.project_edit.text().strip()
        self.config.notion_token = self.token_edit.text().strip()
        self.config.notion_database_id = self.db_edit.text().strip()
        self.config.dry_run = self.dry_run_box.isChecked()
        self.config.notion_write_allowlist = [
            prop for prop, box in self.prop_boxes.items() if box.isChecked()
        ]
        self.config.save()
        return self.config
