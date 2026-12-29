"""Manage Projects dialog — add/remove projects and edit each one's paths,
Notion credentials, AE template, and which pipeline stages are enabled."""

from __future__ import annotations

import copy
from typing import List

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
    QListWidget,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..app_config import Project
from ..notion import NotionClient, NotionError, normalize_database_id


class ManageProjectsDialog(QDialog):
    """Dialog to add, edit, remove and select projects (committed on Save)."""

    def __init__(self, projects: List[Project], active_name: str, parent=None):
        """Build the dialog working on copies of *projects*, selecting *active_name*."""
        super().__init__(parent)
        self.setWindowTitle("Manage Projects")
        self.setMinimumSize(760, 460)
        # Work on copies; commit to the caller only on Save.
        self._projects: List[Project] = [copy.deepcopy(p) for p in projects]
        self._current: int = -1

        root = QHBoxLayout(self)

        # Left: project list + add/remove.
        left = QVBoxLayout()
        self.list = QListWidget()
        self.list.currentRowChanged.connect(self._on_row_changed)
        left.addWidget(self.list)
        row = QHBoxLayout()
        add_btn = QPushButton("Add")
        add_btn.setToolTip("Create a new, empty project entry.")
        add_btn.clicked.connect(self._add_project)
        rm_btn = QPushButton("Remove")
        rm_btn.setToolTip("Delete the selected project entry (does not touch files).")
        rm_btn.clicked.connect(self._remove_project)
        row.addWidget(add_btn)
        row.addWidget(rm_btn)
        left.addLayout(row)
        root.addLayout(left, 1)

        # Right: editor for the selected project.
        self.editor = self._build_editor()
        root.addWidget(self.editor, 2)

        # Populate + select.
        self._reload_list(select_name=active_name)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self._on_save)
        buttons.rejected.connect(self.reject)
        left.addWidget(buttons)

    # ----- editor construction --------------------------------------------
    def _build_editor(self) -> QWidget:
        """Build and return the right-hand editor pane for one project."""
        w = QWidget()
        outer = QVBoxLayout(w)
        form = QFormLayout()

        self.name_edit = QLineEdit()
        self.name_edit.setToolTip("A label for this project (shown in the Project dropdown).")
        form.addRow("Name", self.name_edit)
        self.path_edit, path_row = self._path_row(self._browse_dir)
        self.path_edit.setToolTip("The project root; shots are found under 01_ANIMATION/…_SHOTS.")
        form.addRow("Project folder", path_row)
        self.bg_edit, bg_row = self._path_row(self._browse_dir)
        self.bg_edit.setToolTip("Folder holding one sub-folder per BG, named to match Notion.")
        form.addRow("BG library", bg_row)
        self.edit_folder_edit, edit_row = self._path_row(self._browse_dir)
        self.edit_folder_edit.setPlaceholderText("e.g. …/02_EDIT (holds the rough-cut .prproj)")
        self.edit_folder_edit.setToolTip(
            "Folder with the rough-cut Premiere projects; 'Open in Premiere' "
            "opens the highest-version one here.")
        form.addRow("Edit folder", edit_row)
        self.token_edit = QLineEdit()
        self.token_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.token_edit.setPlaceholderText("Notion integration token (stored locally)")
        self.token_edit.setToolTip(
            "Your Notion integration token. Stored locally (chmod 600), never in source.")
        form.addRow("Notion token", self.token_edit)
        self.db_edit = QLineEdit()
        self.db_edit.setPlaceholderText("Database id or pasted Notion URL")
        self.db_edit.setToolTip("The tracker database: paste its id or full Notion URL.")
        form.addRow("Notion database", self.db_edit)
        self.tmpl_edit, tmpl_row = self._path_row(self._browse_aep)
        self.tmpl_edit.setToolTip("The .aep template opened for AE assembly (bins pre-built).")
        form.addRow("AE template", tmpl_row)
        outer.addLayout(form)

        stages = QGroupBox("Pipeline stages")
        sl = QVBoxLayout(stages)
        self.cb_roto = QCheckBox("Roto (Photoshop sequencing)")
        self.cb_roto.setToolTip(
            "Build a layered PSD per asset and run the roto action on each frame.")
        self.cb_bg = QCheckBox("BG → PSD (off = import existing PSD)")
        self.cb_bg.setToolTip(
            "On: convert the BG image to a PSD in its folder, then import that.\n"
            "Off: import the highest-version PSD already in the BG folder "
            "(falls back to the raw image if there's no PSD).\n"
            "Either way the BG is imported into the AE template (unless it's "
            "flagged animated)."
        )
        self.cb_ae = QCheckBox("AE assembly")
        self.cb_ae.setToolTip("Import BG + roto PSDs + reference media into the "
                              "AE template and save the composite .aep.")
        for cb in (self.cb_roto, self.cb_bg, self.cb_ae):
            sl.addWidget(cb)
        outer.addWidget(stages)

        test_row = QHBoxLayout()
        test_btn = QPushButton("Test Notion connection")
        test_btn.setToolTip("Check the token and database id reach the tracker.")
        test_btn.clicked.connect(self._test_notion)
        self.test_label = QLabel("")
        self.test_label.setWordWrap(True)
        test_row.addWidget(test_btn)
        test_row.addWidget(self.test_label, 1)
        outer.addLayout(test_row)
        outer.addStretch(1)
        return w

    def _path_row(self, browse_slot):
        """Return a ``(line edit, row widget)`` pair with a Browse… button."""
        edit = QLineEdit()
        btn = QPushButton("Browse…")
        btn.clicked.connect(lambda: browse_slot(edit))
        box = QHBoxLayout()
        box.setContentsMargins(0, 0, 0, 0)
        wrap = QWidget()
        wrap.setLayout(box)
        box.addWidget(edit)
        box.addWidget(btn)
        return edit, wrap

    # ----- browse helpers --------------------------------------------------
    def _browse_dir(self, edit: QLineEdit):
        """Pick a folder and put it in *edit*."""
        path = QFileDialog.getExistingDirectory(self, "Select folder", edit.text() or "")
        if path:
            edit.setText(path)

    def _browse_aep(self, edit: QLineEdit):
        """Pick an ``.aep`` template file and put it in *edit*."""
        path, _ = QFileDialog.getOpenFileName(
            self, "Select AE template", edit.text() or "", "After Effects Project (*.aep)"
        )
        if path:
            edit.setText(path)

    # ----- list <-> form ---------------------------------------------------
    def _reload_list(self, select_name: str = ""):
        """Rebuild the project list widget and select *select_name* (or the first)."""
        self.list.blockSignals(True)
        self.list.clear()
        for p in self._projects:
            self.list.addItem(p.name)
        self.list.blockSignals(False)
        idx = 0
        for i, p in enumerate(self._projects):
            if p.name == select_name:
                idx = i
                break
        if self._projects:
            self.list.setCurrentRow(idx)
        else:
            self._current = -1
            self._load_form(None)

    def _on_row_changed(self, row: int):
        """Flush the previous selection's edits, then load the newly selected one."""
        self._flush_form()          # save edits of the previously selected one
        self._current = row
        self._load_form(self._projects[row] if 0 <= row < len(self._projects) else None)

    def _load_form(self, p):
        """Populate the editor from project *p* (or clear/disable it if ``None``)."""
        enabled = p is not None
        self.editor.setEnabled(enabled)
        self.test_label.setText("")
        if not enabled:
            for e in (self.name_edit, self.path_edit, self.bg_edit,
                      self.token_edit, self.db_edit, self.tmpl_edit):
                e.clear()
            return
        self.name_edit.setText(p.name)
        self.path_edit.setText(p.project_path)
        self.bg_edit.setText(p.bg_library_path)
        self.edit_folder_edit.setText(p.edit_folder_path)
        self.token_edit.setText(p.notion_token)
        self.db_edit.setText(p.notion_database_id)
        self.tmpl_edit.setText(p.ae_template_path)
        self.cb_roto.setChecked(p.roto_enabled)
        self.cb_bg.setChecked(p.bg_to_psd_enabled)
        self.cb_ae.setChecked(p.ae_assembly_enabled)

    def _flush_form(self):
        """Write the editor fields back onto the currently selected project."""
        if not (0 <= self._current < len(self._projects)):
            return
        p = self._projects[self._current]
        name = self.name_edit.text().strip() or p.name
        p.name = name
        p.project_path = self.path_edit.text().strip()
        p.bg_library_path = self.bg_edit.text().strip()
        p.edit_folder_path = self.edit_folder_edit.text().strip()
        p.notion_token = self.token_edit.text().strip()
        p.notion_database_id = normalize_database_id(self.db_edit.text())
        p.ae_template_path = self.tmpl_edit.text().strip()
        p.roto_enabled = self.cb_roto.isChecked()
        p.bg_to_psd_enabled = self.cb_bg.isChecked()
        p.ae_assembly_enabled = self.cb_ae.isChecked()
        # Keep the list label in sync with a renamed project.
        item = self.list.item(self._current)
        if item and item.text() != name:
            self.list.blockSignals(True)
            item.setText(name)
            self.list.blockSignals(False)

    # ----- actions ---------------------------------------------------------
    def _add_project(self):
        """Append a new project with a unique default name and select it."""
        self._flush_form()
        base, name, n = "New Project", "New Project", 2
        existing = {p.name for p in self._projects}
        while name in existing:
            name = f"{base} {n}"
            n += 1
        self._projects.append(Project(name=name))
        self._reload_list(select_name=name)

    def _remove_project(self):
        """Delete the selected project entry (does not touch files on disk)."""
        if not (0 <= self._current < len(self._projects)):
            return
        del self._projects[self._current]
        self._current = -1
        self._reload_list()

    def _test_notion(self):
        """Test the entered Notion credentials and show the result inline."""
        token = self.token_edit.text().strip()
        db = self.db_edit.text().strip()
        try:
            msg = NotionClient(token, db).test_connection()
            self.test_label.setStyleSheet("color: #2e7d32;")
            self.test_label.setText("✓ " + msg)
        except NotionError as e:
            self.test_label.setStyleSheet("color: #c62828;")
            self.test_label.setText("✗ " + str(e))

    def _on_save(self):
        """Flush edits, drop empty/duplicate entries, and accept the dialog."""
        self._flush_form()
        # Drop unnamed dupes / empties defensively.
        seen, cleaned = set(), []
        for p in self._projects:
            if p.name and p.name not in seen:
                seen.add(p.name)
                cleaned.append(p)
        self._projects = cleaned
        self.accept()

    # ----- result ----------------------------------------------------------
    def result_projects(self) -> List[Project]:
        """Return the edited list of projects (after Save)."""
        return self._projects

    def selected_name(self) -> str:
        """Return the name of the currently selected project."""
        item = self.list.currentItem()
        return item.text() if item else (self._projects[0].name if self._projects else "")
