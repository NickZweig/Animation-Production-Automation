"""The production manager window.

Layout mirrors the workflow: what the project looks like (shots), what the app
proposes to do about it (plan), and what happened (log). The plan table is the
safety mechanism -- every row is an individually approvable change, colour-
coded by risk, and nothing is executed until Apply is pressed and confirmed.
"""

from __future__ import annotations

from pathlib import Path
from typing import Dict, List, Optional

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QAction, QBrush, QColor, QFont
from PySide6.QtWidgets import (
    QCheckBox,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QListWidget,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QToolBar,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from animprod_core.config import CoreConfig
from animprod_core.dcc.apps import probe_all
from animprod_core.dcc.harmony import availability as harmony_availability
from animprod_core.fsops import undo_journal
from animprod_core.plan import (
    KIND_NOTION_SET,
    RISK_CAUTION,
    RISK_DESTRUCTIVE,
    RISK_SAFE,
    Plan,
)

from ..service import ProdManager
from .settings_dialog import SettingsDialog
from .workers import WorkerRunner

RISK_COLOURS = {
    RISK_SAFE: QColor("#1b5e20"),
    RISK_CAUTION: QColor("#8a5300"),
    RISK_DESTRUCTIVE: QColor("#8e1616"),
}
EVIDENCE_COLOURS = {"delivered": QColor("#1b5e20"), "started": QColor("#8a5300")}


def _check_state(on: bool) -> Qt.CheckState:
    """Return the Qt check state for a boolean.

    Parameters
    ----------
    on : bool
        Whether the item should be checked.

    Returns
    -------
    Qt.CheckState
        ``Checked`` when *on* is true, otherwise ``Unchecked``.
    """
    return Qt.CheckState.Checked if on else Qt.CheckState.Unchecked


class LogBridge(QObject):
    """Marshals log lines from worker threads onto the UI thread."""

    message = Signal(str)


class MainWindow(QMainWindow):
    """The Production Manager main window: shots, the plan, and the log."""

    def __init__(self, config: Optional[CoreConfig] = None):
        """Build the window and engine, then invite the user to refresh."""
        super().__init__()
        self.setWindowTitle("Lizards Production Manager")
        self.resize(1280, 860)

        self.bridge = LogBridge()
        self.bridge.message.connect(self._append_log)
        self.manager = ProdManager(config=config, log=self.bridge.message.emit)
        self.runner = WorkerRunner()
        self.plan: Optional[Plan] = None

        self._build_toolbar()
        self._build_body()
        self._update_project_label()
        self._log("Ready. Open a project and press Refresh.")
        if not self.manager.config.has_notion_token():
            self._log("No Notion token set -- Settings... to add one.")

    # ----- construction ---------------------------------------------------
    def _build_toolbar(self) -> None:
        """Create the top toolbar (Open/Refresh/Settings/Applications)."""
        bar = QToolBar("Main")
        bar.setMovable(False)
        self.addToolBar(bar)

        def _tip(action: QAction, text: str) -> None:
            """Set *text* as both the tooltip and status tip of *action*."""
            action.setToolTip(text)
            action.setStatusTip(text)

        open_action = QAction("Open Project...", self)
        _tip(open_action, "Choose the production root folder to work on.")
        open_action.triggered.connect(self.choose_project)
        bar.addAction(open_action)

        self.refresh_action = QAction("Refresh", self)
        _tip(self.refresh_action, "Re-scan the tracker and the files on disk.")
        self.refresh_action.triggered.connect(self.refresh)
        bar.addAction(self.refresh_action)

        settings_action = QAction("Settings...", self)
        _tip(settings_action, "Set the production root, Notion token/database and dry-run.")
        settings_action.triggered.connect(self.open_settings)
        bar.addAction(settings_action)

        apps_action = QAction("Applications...", self)
        _tip(apps_action, "Report which creative apps are installed and resolved.")
        apps_action.triggered.connect(self.show_apps)
        bar.addAction(apps_action)

        bar.addSeparator()
        self.project_label = QLabel("")
        bar.addWidget(self.project_label)

    def _build_body(self) -> None:
        """Build the central layout: shots table, plan panel and log view."""
        splitter = QSplitter(Qt.Orientation.Vertical)

        # --- shots ---------------------------------------------------------
        self.shot_table = QTableWidget(0, 0)
        self.shot_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.shot_table.setSelectionMode(QTableWidget.SelectionMode.ExtendedSelection)
        self.shot_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.shot_table.setAlternatingRowColors(True)
        self.shot_table.horizontalHeader().setStretchLastSection(True)
        splitter.addWidget(self._wrap("Shots -- tracker status / files on disk", self.shot_table))

        # --- plan ----------------------------------------------------------
        plan_widget = QWidget()
        plan_layout = QVBoxLayout(plan_widget)
        plan_layout.setContentsMargins(0, 0, 0, 0)

        controls = QHBoxLayout()
        controls.addWidget(QLabel("Plan:"))
        plan_tips = {
            "create": "Preview folders to create for tracker shots missing on disk.",
            "organise": "Preview moves/renames that tidy stray files to the convention.",
            "update": "Preview Notion status changes implied by the files on disk.",
            "all": "Preview create + organise + update together.",
        }
        for label, phase in (("Create folders", "create"),
                             ("Organise files", "organise"),
                             ("Update Notion", "update"),
                             ("Everything", "all")):
            button = QPushButton(label)
            button.setToolTip(plan_tips[phase] + " Nothing is applied until you click Apply.")
            button.clicked.connect(lambda _=False, p=phase: self.build_plan(p))
            controls.addWidget(button)
        controls.addSpacing(16)
        self.limit_box = QCheckBox("only selected shots")
        self.limit_box.setToolTip("Restrict the plan to the shots selected in the table above.")
        self.rename_box = QCheckBox("propose renames")
        self.rename_box.setToolTip("Include rename proposals (off = moves only, no renaming).")
        self.rename_box.setChecked(True)
        self.seed_box = QCheckBox("seed templates")
        self.seed_box.setToolTip("Also drop starter template files into newly created folders.")
        for box in (self.limit_box, self.rename_box, self.seed_box):
            controls.addWidget(box)
        controls.addStretch(1)
        plan_layout.addLayout(controls)

        self.tabs = QTabWidget()
        self.action_tree = QTreeWidget()
        self.action_tree.setHeaderLabels(["Apply", "Shot", "Action", "Why"])
        for col, tip in enumerate((
            "Tick to include this action when you Apply.",
            "The shot the action affects.",
            "What the action does.",
            "Why it was proposed (the evidence or rule).",
        )):
            self.action_tree.headerItem().setToolTip(col, tip)
        self.action_tree.setRootIsDecorated(False)
        self.action_tree.setAlternatingRowColors(True)
        header = self.action_tree.header()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.tabs.addTab(self.action_tree, "Proposed actions")

        self.notes_list = QListWidget()
        self.tabs.addTab(self.notes_list, "For review")
        self.warnings_list = QListWidget()
        self.tabs.addTab(self.warnings_list, "Warnings")
        plan_layout.addWidget(self.tabs)

        buttons = QHBoxLayout()
        for label, handler, tip in (
            ("Select all", lambda: self._set_all(True), "Tick every proposed action."),
            ("Select none", lambda: self._set_all(False), "Un-tick every proposed action."),
            ("Safe only", self._select_safe_only,
             "Tick only additive (safe) actions; leave risky ones unticked."),
        ):
            button = QPushButton(label)
            button.setToolTip(tip)
            button.clicked.connect(handler)
            buttons.addWidget(button)
        buttons.addStretch(1)
        self.undo_button = QPushButton("Undo last run")
        self.undo_button.setToolTip("Reverse the most recently applied run from its journal.")
        self.undo_button.clicked.connect(self.undo_last)
        buttons.addWidget(self.undo_button)
        self.apply_button = QPushButton("Apply selected...")
        self.apply_button.setToolTip("Apply the ticked actions for real (asks to confirm first).")
        font = QFont()
        font.setBold(True)
        self.apply_button.setFont(font)
        self.apply_button.clicked.connect(self.apply_plan)
        self.apply_button.setEnabled(False)
        buttons.addWidget(self.apply_button)
        plan_layout.addLayout(buttons)

        splitter.addWidget(
            self._wrap("Proposed changes -- nothing happens until you apply", plan_widget)
        )

        # --- log -----------------------------------------------------------
        self.log_view = QPlainTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setMaximumBlockCount(5000)
        splitter.addWidget(self._wrap("Log", self.log_view))

        splitter.setSizes([320, 380, 160])
        self.setCentralWidget(splitter)

    @staticmethod
    def _wrap(title: str, widget: QWidget) -> QWidget:
        """Return *widget* wrapped in a titled container for the splitter."""
        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setContentsMargins(8, 6, 8, 6)
        label = QLabel(title)
        font = QFont()
        font.setBold(True)
        label.setFont(font)
        layout.addWidget(label)
        layout.addWidget(widget)
        return container

    # ----- helpers --------------------------------------------------------
    def _log(self, message: str) -> None:
        """Append a line to the log view (thread-safe via the bridge signal)."""
        self.bridge.message.emit(message)

    def _append_log(self, message: str) -> None:
        """Slot that writes a message into the log widget on the UI thread."""
        self.log_view.appendPlainText(message)

    def _update_project_label(self) -> None:
        """Refresh the toolbar label showing the current project root."""
        root = self.manager.config.project_root or "(no project selected)"
        self.project_label.setText(f"   {root}")

    def _busy(self, busy: bool) -> None:
        """Enable/disable the Refresh and Apply controls while work runs."""
        self.refresh_action.setEnabled(not busy)
        self.apply_button.setEnabled(not busy and bool(self.plan and self.plan.actions))

    def selected_codes(self) -> Optional[List[str]]:
        """Shot codes selected in the table, or ``None`` unless the limit box is on."""
        if not self.limit_box.isChecked():
            return None
        rows = {index.row() for index in self.shot_table.selectedIndexes()}
        codes = [
            item.text()
            for row in sorted(rows)
            if (item := self.shot_table.item(row, 0)) is not None
        ]
        return codes or None

    # ----- actions --------------------------------------------------------
    def choose_project(self) -> None:
        """Prompt for the production root, save it, and refresh."""
        start = self.manager.config.project_root or str(Path.home())
        chosen = QFileDialog.getExistingDirectory(self, "Select the production root", start)
        if not chosen:
            return
        self.manager.config.project_root = chosen
        self.manager.config.save()
        self._update_project_label()
        self.refresh()

    def open_settings(self) -> None:
        """Open the settings dialog and apply any changes the user saves."""
        dialog = SettingsDialog(self.manager.config, self.manager.profile, self)
        if dialog.exec():
            dialog.apply_to_config()
            self.manager.reset_client()
            self._update_project_label()
            self._log("Settings saved.")

    def show_apps(self) -> None:
        """Show which creative applications are installed, in a message box."""
        lines = [info.describe() for info in probe_all()]
        lines.append("")
        lines.append(harmony_availability().message)
        QMessageBox.information(self, "Creative applications", "\n".join(lines))

    def refresh(self) -> None:
        """Re-scan the project and tracker on a worker thread."""
        if not self.manager.config.project_root:
            self.choose_project()
            return
        self._busy(True)
        self._log("")
        self.runner.start(
            self.manager.refresh,
            on_done=self._on_refreshed,
            on_error=self._on_error,
        )

    def _on_refreshed(self, _states) -> None:
        """Slot: repopulate the shots table after a successful refresh."""
        self._populate_shots()
        self._busy(False)
        if self.manager.notion_error:
            self._log(f"Notion: {self.manager.notion_error}")

    def _on_error(self, message: str) -> None:
        """Slot: report a background-job failure in the log and a dialog."""
        self._busy(False)
        self._log(f"ERROR: {message}")
        QMessageBox.critical(self, "Error", message)

    def _populate_shots(self) -> None:
        """Fill the shots table from the manager's current states."""
        stages = self.manager.profile.derivable_stages()
        headers = ["Shot", "Where", "Tracker"] + [s.label for s in stages]
        table = self.shot_table
        table.clear()
        table.setColumnCount(len(headers))
        table.setHorizontalHeaderLabels(headers)
        states = self.manager.states
        table.setRowCount(len(states))

        for row, code in enumerate(sorted(states)):
            state = states[code]
            table.setItem(row, 0, QTableWidgetItem(code))
            table.setItem(row, 1, QTableWidgetItem(state.origin))
            titles = ", ".join(r.title for r in state.rows) or "-"
            table.setItem(row, 2, QTableWidgetItem(titles))
            for offset, stage in enumerate(stages):
                stage_state = state.stage(stage.key)
                value = (stage_state.notion_value or "-") if stage_state else "-"
                files = len(stage_state.files) if stage_state else 0
                item = QTableWidgetItem(f"{value} / {files}")
                colour = EVIDENCE_COLOURS.get(stage_state.evidence if stage_state else "")
                if colour:
                    item.setForeground(QBrush(colour))
                item.setToolTip(
                    f"{stage.notion_prop}: {value}\n{stage.folder}/: {files} file(s)"
                )
                table.setItem(row, 3 + offset, item)
        table.resizeColumnsToContents()

    def build_plan(self, phase: str) -> None:
        """Build the plan for *phase* on a worker thread (changes nothing)."""
        if not self.manager.states:
            self._log("Nothing scanned yet -- refreshing first.")
            self.refresh()
            return
        only = self.selected_codes()
        seed = self.seed_box.isChecked()
        rename = self.rename_box.isChecked()

        def job():
            """Build the requested plan for the worker thread."""
            if phase == "create":
                return self.manager.plan_create(seed_templates=seed, only=only)
            if phase == "organise":
                return self.manager.plan_organise(rename=rename, only=only)
            if phase == "update":
                return self.manager.plan_update(only=only)
            return self.manager.plan_all(seed_templates=seed, rename=rename, only=only)

        self._busy(True)
        self._log(f"Building '{phase}' plan...")
        self.runner.start(job, on_done=self._on_planned, on_error=self._on_error)

    def _on_planned(self, plan: Plan) -> None:
        """Slot: show a freshly built plan and report its totals."""
        self.plan = plan
        self._populate_plan()
        self._busy(False)
        self._log(
            f"Plan ready: {len(plan.actions)} proposed action(s), "
            f"{len(plan.notes)} for review, {len(plan.warnings)} warning(s). "
            "Nothing has changed."
        )

    def _populate_plan(self) -> None:
        """Fill the actions tree, notes and warnings tabs from the current plan."""
        tree = self.action_tree
        tree.clear()
        self.notes_list.clear()
        self.warnings_list.clear()
        if self.plan is None:
            return

        for action in self.plan.sorted_for_review():
            item = QTreeWidgetItem([
                "", action.shot or "-", action.summary, action.reason
            ])
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(0, _check_state(action.selected))
            colour = RISK_COLOURS.get(action.risk)
            if colour:
                item.setForeground(2, QBrush(colour))
            tooltip = action.detail or action.summary
            item.setToolTip(2, f"{tooltip}\n\nkind: {action.kind}  risk: {action.risk}")
            item.setData(0, Qt.ItemDataRole.UserRole, action)
            tree.addTopLevelItem(item)

        for note in self.plan.notes:
            self.notes_list.addItem(note)
        for warning in self.plan.warnings:
            self.warnings_list.addItem(warning)

        self.tabs.setTabText(0, f"Proposed actions ({len(self.plan.actions)})")
        self.tabs.setTabText(1, f"For review ({len(self.plan.notes)})")
        self.tabs.setTabText(2, f"Warnings ({len(self.plan.warnings)})")
        self.apply_button.setEnabled(bool(self.plan.actions))

    def _iter_items(self):
        """Yield each ``(tree item, Action)`` pair in the actions tree."""
        for index in range(self.action_tree.topLevelItemCount()):
            item = self.action_tree.topLevelItem(index)
            if item is None:
                continue
            yield item, item.data(0, Qt.ItemDataRole.UserRole)

    def _set_all(self, checked: bool) -> None:
        """Tick or un-tick every proposed action."""
        for item, _action in self._iter_items():
            item.setCheckState(0, _check_state(checked))

    def _select_safe_only(self) -> None:
        """Tick only the safe (additive) actions; un-tick the rest."""
        for item, action in self._iter_items():
            item.setCheckState(0, _check_state(action.risk == RISK_SAFE))

    def _sync_selection(self) -> None:
        """Copy the tree's check states back onto each action's ``selected``."""
        for item, action in self._iter_items():
            action.selected = item.checkState(0) == Qt.CheckState.Checked

    def apply_plan(self) -> None:
        """Confirm, then apply the ticked actions for real on a worker thread."""
        if self.plan is None:
            return
        self._sync_selection()
        chosen = self.plan.selected_actions
        if not chosen:
            QMessageBox.information(self, "Apply", "Nothing is ticked.")
            return

        counts: Dict[str, int] = {}
        for action in chosen:
            counts[action.kind] = counts.get(action.kind, 0) + 1
        notion_writes = [a for a in chosen if a.kind == KIND_NOTION_SET]
        risky = [a for a in chosen if a.risk != RISK_SAFE]

        lines = [f"About to apply {len(chosen)} action(s):", ""]
        lines += [f"  {kind}: {count}" for kind, count in sorted(counts.items())]
        if notion_writes:
            lines += ["", f"{len(notion_writes)} of these WRITE TO YOUR NOTION TRACKER:"]
            lines += [f"  {a.summary}" for a in notion_writes[:8]]
            if len(notion_writes) > 8:
                lines.append(f"  ... and {len(notion_writes) - 8} more")
        if risky:
            lines += ["", f"{len(risky)} move/rename/write existing state."]
        lines += ["", "File actions are journalled and can be undone.",
                  "Notion writes cannot be undone automatically."]

        confirm = QMessageBox(self)
        confirm.setWindowTitle("Apply changes")
        confirm.setIcon(QMessageBox.Icon.Warning)
        confirm.setText("\n".join(lines))
        confirm.setStandardButtons(
            QMessageBox.StandardButton.Cancel | QMessageBox.StandardButton.Ok
        )
        confirm.setDefaultButton(QMessageBox.StandardButton.Cancel)
        if confirm.exec() != QMessageBox.StandardButton.Ok:
            self._log("Apply cancelled.")
            return

        self._busy(True)
        self._log(f"Applying {len(chosen)} action(s)...")
        self.runner.start(
            lambda: self.manager.apply(self.plan, dry_run=False),
            on_done=self._on_applied,
            on_error=self._on_error,
        )

    def _on_applied(self, report) -> None:
        """Slot: report an apply run's result and re-scan to reflect it."""
        self._log(f"Applied {report.applied}, failed {report.failed}.")
        if report.journal_path:
            self._log(f"Journal: {report.journal_path}")
        self._busy(False)
        self._populate_plan()
        self._log("Re-scanning to pick up the changes...")
        self.refresh()

    def undo_last(self) -> None:
        """Confirm and reverse the most recent applied run from its journal."""
        journal_dir = self.manager.config.journal_dir()
        journals = sorted(journal_dir.glob("journal-*.jsonl")) if journal_dir.is_dir() else []
        if not journals:
            QMessageBox.information(self, "Undo", "No applied runs to undo.")
            return
        latest = journals[-1]
        if QMessageBox.question(
            self, "Undo",
            f"Reverse every file action from:\n{latest.name}?\n\n"
            "Notion writes are not reversed.",
        ) != QMessageBox.StandardButton.Yes:
            return
        self._busy(True)

        def on_undone(count) -> None:
            """Slot: report how many actions were undone and re-scan."""
            self._log(f"Undone {count} action(s).")
            self.refresh()

        self.runner.start(
            lambda: undo_journal(latest, log=self.bridge.message.emit),
            on_done=on_undone,
            on_error=self._on_error,
        )
