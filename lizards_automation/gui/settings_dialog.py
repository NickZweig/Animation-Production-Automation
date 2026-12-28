"""Settings dialog: Notion token/db, AE template, Adobe app names, dry-run."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
)

from ..app_config import AppConfig
from ..notion import NotionClient, NotionError, normalize_database_id
from ..project_profile import DEFAULT_PROFILE


class SettingsDialog(QDialog):
    def __init__(self, config: AppConfig, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Settings")
        self.setMinimumWidth(560)
        self._config = config

        form = QFormLayout()

        self.token_edit = QLineEdit(config.notion_token)
        self.token_edit.setEchoMode(QLineEdit.Password)
        self.token_edit.setPlaceholderText("secret_… (stored locally, never in source)")
        form.addRow("Notion token", self.token_edit)

        self.db_edit = QLineEdit(config.notion_database_id)
        form.addRow("Notion database id", self.db_edit)

        # AE template override (blank => derived from project profile).
        tmpl_row = QHBoxLayout()
        self.template_edit = QLineEdit(config.ae_template_path)
        self.template_edit.setPlaceholderText(
            f"(default: <project>/{DEFAULT_PROFILE.ae_template_relpath})"
        )
        browse = QPushButton("Browse…")
        browse.clicked.connect(self._browse_template)
        tmpl_row.addWidget(self.template_edit)
        tmpl_row.addWidget(browse)
        form.addRow("AE template .aep", tmpl_row)

        self.dry_run_cb = QCheckBox("Dry run (log actions only, don't drive Adobe)")
        self.dry_run_cb.setChecked(config.dry_run)
        form.addRow("", self.dry_run_cb)

        self.test_label = QLabel("")
        self.test_label.setWordWrap(True)
        test_btn = QPushButton("Test Notion connection")
        test_btn.clicked.connect(self._test_notion)

        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(test_btn)
        layout.addWidget(self.test_label)
        layout.addWidget(buttons)

    def _browse_template(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Select AE template", "", "After Effects Project (*.aep)"
        )
        if path:
            self.template_edit.setText(path)

    def _test_notion(self):
        token = self.token_edit.text().strip() or self._config.resolved_notion_token()
        try:
            client = NotionClient(token, self.db_edit.text().strip())
            msg = client.test_connection()
            self.test_label.setStyleSheet("color: #2e7d32;")
            self.test_label.setText("✓ " + msg)
        except NotionError as e:
            self.test_label.setStyleSheet("color: #c62828;")
            self.test_label.setText("✗ " + str(e))

    def apply_to(self, config: AppConfig) -> None:
        config.notion_token = self.token_edit.text().strip()
        config.notion_database_id = normalize_database_id(self.db_edit.text())
        config.ae_template_path = self.template_edit.text().strip()
        config.dry_run = self.dry_run_cb.isChecked()
