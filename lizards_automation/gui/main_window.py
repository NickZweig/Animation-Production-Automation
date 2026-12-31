"""Main application window."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import List, Optional, Tuple, Union

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QAction, QBrush, QColor, QDesktopServices
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFileSystemModel,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QToolBar,
    QTreeView,
    QVBoxLayout,
    QWidget,
)

from animprod_core.dcc import version_check

from .. import APP_NAME, __version__
from ..adobe import premiere
from ..app_config import AppConfig
from ..models import CompStatus, Shot, ShotState
from ..notion import normalize_database_id
from ..project_profile import DEFAULT_PROFILE
from .projects_dialog import ManageProjectsDialog
from .workers import EditExportWorker, PipelineWorker, ScanWorker

_STATE_COLORS = {
    ShotState.DONE: "#9e9e9e",
    ShotState.QUEUED: "#1565c0",
    ShotState.NEEDS_PROCESSING: "#ef6c00",
    ShotState.IDLE: "#000000",
}

# Row tint by compositing status (translucent so text stays readable + theme-safe).
_COMP_TINT = {
    CompStatus.DONE: QColor(27, 94, 32, 90),        # dark green
    CompStatus.READY: QColor(76, 175, 80, 55),      # green
    CompStatus.IN_PROGRESS: QColor(255, 193, 7, 60),  # yellow
    CompStatus.NOT_READY: QColor(244, 67, 54, 50),  # red
}

# Order used when sorting by comp status (matches the listed order).
_COMP_SORT_RANK = {
    CompStatus.DONE: 0,
    CompStatus.READY: 1,
    CompStatus.IN_PROGRESS: 2,
    CompStatus.NOT_READY: 3,
}

# Sort priority for the State column — Ready-for-Comp floats to the top.
_STATE_SORT_RANK = {
    ShotState.QUEUED: 0,
    ShotState.NEEDS_PROCESSING: 1,
    ShotState.IDLE: 2,
    ShotState.DONE: 3,
}


class MainWindow(QMainWindow):
    """The Lizards Automation main window: shots table, controls and log."""

    def __init__(self):
        """Build the window, restore the active project, and report readiness."""
        super().__init__()
        self.config = AppConfig.load()
        self.shots: List[Shot] = []
        self._visible: List[Shot] = []  # rows currently shown (after status filter)
        self._status_filter: Optional[CompStatus] = None  # None = All
        self._checked: set = set()   # base codes of checked shots (multi-select)
        # A column index (int) or "comp" for the compositing-status sort.
        self._sort_col: Union[int, str] = 3  # default sort: State column…
        self._sort_desc: bool = False  # …ascending => Ready for Comp on top
        self._scan_worker: Optional[ScanWorker] = None
        self._pipe_worker: Optional[PipelineWorker] = None
        self._edit_worker: Optional[EditExportWorker] = None

        self.setWindowTitle(f"{APP_NAME} v{__version__}")
        self.resize(1160, 720)

        self._build_toolbar()
        self._build_central()
        self._build_statusbar()

        # Restore the active project into the browser.
        self._rebuild_projects_combo()
        root = self._project_root()
        if root is not None and root.exists():
            self.tree.setRootIndex(self.fs_model.index(str(root)))
        self._refresh_status()
        self.log(f"{APP_NAME} ready. Open a project and Scan to begin.")
        if self.config.dry_run:
            self.log("DRY RUN is ON — the pipeline will only log actions. "
                     "Turn off Dry Run to drive Photoshop/After Effects.")
        self._check_adobe_versions()

    def _check_adobe_versions(self):
        """Log a notice if a newer Adobe release is installed than tested.

        Read-only and best-effort: never blocks startup and swallows any
        error from probing the installed apps. Follows propose-then-apply --
        it only notifies and offers a pre-filled issue URL, acting on nothing.
        """
        try:
            notices = version_check.detect_newer()
        except Exception:  # probing /Applications must never break the UI
            return
        if not notices:
            return
        self.log("Newer Adobe version(s) detected than the code was tested on:")
        for notice in notices:
            self.log(f"  • {notice.describe()}")
        self.log(f"  File a compatibility issue: {version_check.issue_url(notices)}")

    # ---- construction -----------------------------------------------------
    def _build_toolbar(self):
        """Build the top toolbar: project picker, scan/run and the action buttons."""
        tb = QToolBar("Main")
        tb.setMovable(False)
        self.addToolBar(tb)

        def add(text, slot, tooltip=""):
            """Create a toolbar QAction wired to *slot*, with an optional tooltip."""
            act = QAction(text, self)
            act.triggered.connect(slot)
            if tooltip:
                act.setToolTip(tooltip)
                act.setStatusTip(tooltip)
            tb.addAction(act)
            return act

        tb.addWidget(QLabel("Project: "))
        self.project_combo = QComboBox()
        self.project_combo.setMinimumWidth(160)
        self.project_combo.setToolTip("Switch between configured projects.")
        self.project_combo.currentIndexChanged.connect(self._on_project_selected)
        tb.addWidget(self.project_combo)
        add("Manage Projects…", self.on_manage_projects,
            "Add, edit or remove projects: paths, Notion credentials, AE template "
            "and which pipeline stages run.")
        tb.addSeparator()
        self.scan_action = add("Scan / Refresh", self.on_scan,
                               "Re-read the shots on disk and their Notion status.")
        self.run_action = add("Run Checked / Selected", self.on_run_selected,
                              "Run the pipeline on the checked shots (or the selected row).")
        self.run_action.setEnabled(False)
        self.edit_action = add(
            "Render for Edit", self.on_render_for_edit,
            "Export checked shots flagged READY FOR EDIT in Notion: render the "
            "AE main comp to Exports/, import into the rough-cut Premiere "
            "project, and place on a new sequence at the shot-code markers.")
        self.edit_action.setEnabled(False)
        tb.addWidget(QLabel(" Codec: "))
        self.codec_combo = QComboBox()
        self.codec_combo.setToolTip(
            "Export codec for Render for Edit: MP4 (H.264) for in-progress "
            "exports, ProRes 422 for finals.")
        for codec_id, spec in DEFAULT_PROFILE.edit_codecs.items():
            self.codec_combo.addItem(spec.label, codec_id)
        self._select_configured_codec()
        self.codec_combo.currentIndexChanged.connect(self._on_codec_changed)
        tb.addWidget(self.codec_combo)
        tb.addSeparator()
        add("Open Notion", self.on_open_notion,
            "Open this project's Notion tracker in your browser.")
        add("Open in Premiere", self.on_open_in_premiere,
            "Open the highest-version rough-cut .prproj from the project's Edit folder.")
        self.dry_run_action = QAction("Dry Run", self)
        self.dry_run_action.setCheckable(True)
        self.dry_run_action.setChecked(self.config.dry_run)
        self.dry_run_action.setToolTip(
            "When on, the pipeline only logs what it would do — nothing is written "
            "and neither Adobe app is launched.")
        self.dry_run_action.setStatusTip(self.dry_run_action.toolTip())
        self.dry_run_action.toggled.connect(self._on_dry_run_toggled)
        tb.addAction(self.dry_run_action)

    def _build_central(self):
        """Build the central area: the shots table/filter controls and log view."""
        splitter = QSplitter(Qt.Orientation.Horizontal)

        # Left: tabs — Shots table + filesystem browser.
        self.tabs = QTabWidget()

        # Shots table with per-row checkboxes for multi-select.
        shots_widget = QWidget()
        shots_layout = QVBoxLayout(shots_widget)
        shots_layout.setContentsMargins(0, 0, 0, 0)

        check_bar = QHBoxLayout()
        for label, slot, tip in (
            ("Check all", lambda: self._check_all(True), "Tick every shot in the table."),
            ("Check queued", self._check_queued,
             "Tick only shots queued in Notion (READY FOR COMP = Done)."),
            ("Clear", lambda: self._check_all(False), "Un-tick every shot."),
        ):
            btn = QPushButton(label)
            btn.setToolTip(tip)
            btn.clicked.connect(slot)
            check_bar.addWidget(btn)
        check_bar.addSpacing(12)
        check_bar.addWidget(QLabel("Sort:"))
        self.sort_combo = QComboBox()
        self.sort_combo.setToolTip("Order the shots table.")
        # (label, sort key) — an int is a column index; "comp" = comp status.
        self._sort_items: List[Tuple[str, Union[int, str]]] = [
            ("Ready first", 3),
            ("Shot #", 0),
            ("Comp status", "comp"),
        ]
        for label, _ in self._sort_items:
            self.sort_combo.addItem(label)
        self.sort_combo.currentIndexChanged.connect(self._on_sort_combo_changed)
        check_bar.addWidget(self.sort_combo)

        check_bar.addSpacing(12)
        check_bar.addWidget(QLabel("Comp status:"))
        self.status_filter = QComboBox()
        self.status_filter.setToolTip("Show only shots with the chosen comp status.")
        # (label, filter value) — None means "All".
        self._status_filter_items = [
            ("All", None),
            ("Done", CompStatus.DONE),
            ("Ready to comp", CompStatus.READY),
            ("In progress", CompStatus.IN_PROGRESS),
            ("Not ready", CompStatus.NOT_READY),
        ]
        for label, _ in self._status_filter_items:
            self.status_filter.addItem(label)
        self.status_filter.currentIndexChanged.connect(self._on_status_filter_changed)
        check_bar.addWidget(self.status_filter)
        check_bar.addStretch(1)
        self.checked_label = QLabel("0 checked")
        check_bar.addWidget(self.checked_label)
        shots_layout.addLayout(check_bar)

        self.table = QTableWidget(0, 7)
        self.table.setHorizontalHeaderLabels(
            ["Shot", "Assets", "Frames", "State", "Comp Status", "BG", "Animated"]
        )
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._table_menu)
        self.table.itemSelectionChanged.connect(self._on_selection_changed)
        self.table.itemChanged.connect(self._on_item_changed)
        self.table.itemDoubleClicked.connect(lambda *_: self.on_run_selected())

        # Resizable columns (drag any divider) + click-to-sort headers.
        hdr = self.table.horizontalHeader()
        hdr.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        hdr.setStretchLastSection(False)
        hdr.setSectionsClickable(True)
        hdr.setSortIndicatorShown(True)
        hdr.sectionClicked.connect(self._on_header_clicked)
        for col, width in enumerate((190, 60, 70, 130, 120, 110, 80)):
            self.table.setColumnWidth(col, width)

        shots_layout.addWidget(self.table)
        self.tabs.addTab(shots_widget, "Shots")

        # Filesystem browser (navigation only).
        self.fs_model = QFileSystemModel()
        self.fs_model.setRootPath("")
        self.tree = QTreeView()
        self.tree.setModel(self.fs_model)
        self.tree.setColumnWidth(0, 320)
        self.tabs.addTab(self.tree, "Browse")

        splitter.addWidget(self.tabs)

        # Right: log console. Create the view first so the Clear button's
        # callback can reference it (and so its type is established).
        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        self.log_view = QPlainTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setStyleSheet("font-family: Menlo, monospace; font-size: 12px;")
        header = QHBoxLayout()
        header.addWidget(QLabel("Log"))
        header.addStretch(1)
        clear_btn = QPushButton("Clear")
        clear_btn.clicked.connect(lambda: self.log_view.clear())
        header.addWidget(clear_btn)
        right_layout.addLayout(header)
        right_layout.addWidget(self.log_view)
        splitter.addWidget(right)

        splitter.setSizes([620, 540])
        self.setCentralWidget(splitter)

    def _build_statusbar(self):
        """Create the bottom status bar label."""
        self.status_label = QLabel("")
        self.statusBar().addWidget(self.status_label)

    # ---- helpers ----------------------------------------------------------
    def log(self, text: str):
        """Append timestamped line(s) of *text* to the log view."""
        stamp = datetime.now().strftime("%H:%M:%S")
        for line in str(text).splitlines() or [""]:
            self.log_view.appendPlainText(f"{stamp}  {line}")

    def _active(self):
        """Return the active project (or ``None``)."""
        return self.config.active()

    def _refresh_status(self):
        """Update the status bar with the active project's paths and mode."""
        p = self._active()
        name = p.name if p else "(no project)"
        proj = (p.project_path if p and p.project_path else "(no path)")
        bg = (p.bg_library_path if p and p.bg_library_path else "(no BG library)")
        token = "token set" if (p and p.has_notion_token()) else "NO token"
        stages = []
        if p:
            if p.roto_enabled:
                stages.append("roto")
            if p.bg_to_psd_enabled:
                stages.append("bg")
            if p.ae_assembly_enabled:
                stages.append("ae")
        dry = "DRY RUN" if self.config.dry_run else "LIVE"
        self.status_label.setText(
            f"[{name}]  {proj}    |    BG: {bg}    |    Notion: {token}"
            f"    |    stages: {'+'.join(stages) or 'none'}    |    {dry}"
        )

    def _project_root(self) -> Optional[Path]:
        """The active project's root path, or ``None`` if unset."""
        p = self._active()
        return Path(p.project_path) if p and p.project_path else None

    def _bg_library(self) -> Optional[Path]:
        """The active project's BG library path, or ``None`` if unset."""
        p = self._active()
        return Path(p.bg_library_path) if p and p.bg_library_path else None

    # ---- projects ---------------------------------------------------------
    def _rebuild_projects_combo(self):
        """Repopulate the project dropdown and select the active project."""
        self.project_combo.blockSignals(True)
        self.project_combo.clear()
        for p in self.config.projects:
            self.project_combo.addItem(p.name)
        active = self._active()
        if active is not None:
            self.project_combo.setCurrentText(active.name)
        self.project_combo.blockSignals(False)

    def _on_project_selected(self, index: int):
        """Switch the active project to the one at *index* and reset the view."""
        if index < 0 or index >= len(self.config.projects):
            return
        name = self.project_combo.itemText(index)
        self.config.set_active(name)
        self.config.save()
        root = self._project_root()
        if root is not None and root.exists():
            self.tree.setRootIndex(self.fs_model.index(str(root)))
        self.shots = []
        self._checked.clear()
        self._refresh_view()
        self._refresh_status()
        self.log(f"Switched to project: {name}")

    def on_manage_projects(self):
        """Open the Manage Projects dialog and apply any saved changes."""
        active = self._active()
        dlg = ManageProjectsDialog(
            self.config.projects, active.name if active else "", self
        )
        if dlg.exec():
            self.config.projects = dlg.result_projects()
            self.config.set_active(dlg.selected_name())
            self.config.save()
            self._rebuild_projects_combo()
            root = self._project_root()
            if root is not None and root.exists():
                self.tree.setRootIndex(self.fs_model.index(str(root)))
            self._refresh_status()
            self.log("Projects saved.")

    def _on_dry_run_toggled(self, checked: bool):
        """Persist the dry-run toggle and reflect it in the status bar/log."""
        self.config.dry_run = checked
        self.config.save()
        self._refresh_status()
        self.log("DRY RUN is ON — pipeline only logs actions."
                 if checked else
                 "LIVE mode — runs will drive Photoshop/After Effects and write files.")

    def _select_configured_codec(self):
        """Select the saved edit codec in the dropdown, else the profile default."""
        want = self.config.edit_codec or DEFAULT_PROFILE.default_edit_codec
        idx = self.codec_combo.findData(want)
        self.codec_combo.setCurrentIndex(idx if idx >= 0 else 0)

    def _on_codec_changed(self, _index: int):
        """Persist the chosen edit-export codec."""
        self.config.edit_codec = self.codec_combo.currentData() or ""
        self.config.save()

    def _selected_codec(self) -> Optional[str]:
        """Return the currently selected edit codec id (or ``None``)."""
        data = self.codec_combo.currentData()
        return str(data) if data else None

    # ---- actions ----------------------------------------------------------
    def on_open_notion(self):
        """Open the active project's Notion tracker in the default browser."""
        p = self._active()
        db = normalize_database_id(p.notion_database_id) if p else ""
        if not db:
            QMessageBox.information(
                self, APP_NAME,
                "No Notion database is configured. Add it in Manage Projects first."
            )
            return
        url = f"https://www.notion.so/{db}"
        QDesktopServices.openUrl(QUrl(url))
        self.log(f"Opening Notion database: {url}")

    def on_open_in_premiere(self):
        """Open the project's rough-cut edit in Premiere (highest version)."""
        p = self._active()
        if p is None:
            QMessageBox.information(self, APP_NAME, "Select a project first.")
            return
        if not p.edit_folder_path:
            QMessageBox.information(
                self, APP_NAME,
                "No Edit folder is set for this project. Add it in "
                "Manage Projects (the folder holding the rough-cut .prproj).",
            )
            return
        edit_folder = Path(p.edit_folder_path)
        rough_cut = premiere.find_rough_cut(edit_folder, DEFAULT_PROFILE)
        self.log(premiere.describe_open(rough_cut, edit_folder))
        if rough_cut is None:
            QMessageBox.warning(
                self, APP_NAME,
                f"No rough-cut .prproj found in:\n{edit_folder}",
            )
            return
        try:
            result = premiere.open_rough_cut(edit_folder, DEFAULT_PROFILE)
            self.log(f"  {result}")
        except Exception as exc:  # launch failure (e.g. Premiere not installed)
            self.log(f"  ERROR: {exc}")
            QMessageBox.warning(
                self, APP_NAME, f"Could not launch Premiere:\n{exc}"
            )

    def on_scan(self):
        """Start a background scan of the active project (and Notion)."""
        root = self._project_root()
        if root is None:
            QMessageBox.information(self, APP_NAME, "Open a project first.")
            return
        if self._scan_worker and self._scan_worker.isRunning():
            return
        self.scan_action.setEnabled(False)
        self.run_action.setEnabled(False)
        self.edit_action.setEnabled(False)
        self._scan_worker = ScanWorker(root, self.config, self)
        self._scan_worker.message.connect(self.log)
        self._scan_worker.finished_ok.connect(self._on_scan_done)
        self._scan_worker.start()

    def _on_scan_done(self, shots: List[Shot], notion_msg: str):
        """Slot: store scanned shots, sort/render them and log a summary."""
        self.shots = shots
        self._apply_sort()   # sorts + repopulates (Ready-for-Comp on top by default)
        self.scan_action.setEnabled(True)
        self.log(notion_msg)
        queued = sum(1 for s in shots if s.state == ShotState.QUEUED)
        done = sum(1 for s in shots if s.state == ShotState.DONE)
        self.log(f"Scan complete: {len(shots)} shot(s), {done} done, {queued} queued.")

    # ----- sorting ---------------------------------------------------------
    def _sort_key(self, col):
        """Return a sort-key function for column *col* (int) or ``"comp"``."""
        if col == "comp":  # by compositing status, then shot number
            return lambda s: (_COMP_SORT_RANK[s.comp_status], s.display_name.lower())
        if col == 1:   # Assets
            return lambda s: len(s.assets)
        if col == 2:   # Frames
            return lambda s: sum(len(a.frames) for a in s.assets)
        if col == 3:   # State — Notion "Ready for Comp" first, then by state
            return lambda s: (
                0 if s.notion.queued else 1,     # READY FOR COMP = Done in Notion
                _STATE_SORT_RANK[s.state],
                s.display_name.lower(),
            )
        if col == 4:   # Comp Status — by compositing status, then shot number
            return lambda s: (_COMP_SORT_RANK[s.comp_status], s.display_name.lower())
        if col == 5:   # BG
            return lambda s: ", ".join(s.notion.bgs).lower()
        if col == 6:   # Animated
            return lambda s: (0 if s.notion.bg_animated else 1)
        return lambda s: s.display_name.lower()   # Shot (col 0) / default

    def _apply_sort(self):
        """Reorder self.shots per the current sort, then repopulate.

        Sorting the underlying list (not just the view) keeps every row->shot
        lookup valid. State sorts by priority so Ready-for-Comp floats to top.
        """
        self.shots.sort(key=self._sort_key(self._sort_col), reverse=self._sort_desc)
        hdr = self.table.horizontalHeader()
        if isinstance(self._sort_col, int):
            order = (
                Qt.SortOrder.DescendingOrder
                if self._sort_desc
                else Qt.SortOrder.AscendingOrder
            )
            hdr.setSortIndicator(self._sort_col, order)
        else:
            # comp-status: no column arrow
            hdr.setSortIndicator(-1, Qt.SortOrder.AscendingOrder)
        self._refresh_view()

    def _on_header_clicked(self, col: int):
        """Sort by the clicked column, flipping direction on a repeat click."""
        # Same column re-clicked flips direction; new column starts ascending.
        if col == self._sort_col:
            self._sort_desc = not self._sort_desc
        else:
            self._sort_col = col
            self._sort_desc = False
        self._sync_sort_combo()
        self._apply_sort()

    def _on_sort_combo_changed(self, index: int):
        """Apply the sort chosen in the Sort dropdown."""
        self._sort_col = self._sort_items[index][1]
        self._sort_desc = False
        self._apply_sort()

    def _sync_sort_combo(self):
        """Reflect a header-click sort in the Sort dropdown when it matches."""
        for i, (_, key) in enumerate(self._sort_items):
            if key == self._sort_col:
                self.sort_combo.blockSignals(True)
                self.sort_combo.setCurrentIndex(i)
                self.sort_combo.blockSignals(False)
                return

    # ----- comp-status filter ---------------------------------------------
    def _on_status_filter_changed(self, index: int):
        """Apply the comp-status filter chosen in the dropdown."""
        self._status_filter = self._status_filter_items[index][1]
        self._refresh_view()

    def _refresh_view(self):
        """Recompute the visible rows (apply the comp-status filter) + render."""
        f = self._status_filter
        self._visible = [s for s in self.shots if f is None or s.comp_status == f]
        self._populate_table()

    def _populate_table(self):
        """Render the visible shots into the table, tinted by comp status."""
        # Block itemChanged while we rebuild, so setCheckState doesn't fire it.
        self.table.blockSignals(True)
        self.table.setRowCount(len(self._visible))
        for row, shot in enumerate(self._visible):
            frames = sum(len(a.frames) for a in shot.assets)
            values = [
                shot.display_name,
                str(len(shot.assets)),
                str(frames),
                shot.state.value,
                shot.comp_status.value,
                ", ".join(shot.notion.bgs),
                "yes" if shot.notion.bg_animated else "",
            ]
            # Tint the whole row by compositing status (translucent -> readable).
            tint = QBrush(_COMP_TINT[shot.comp_status])
            for col, val in enumerate(values):
                item = QTableWidgetItem(val)
                if col == 0:
                    item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                    item.setCheckState(
                        Qt.CheckState.Checked
                        if shot.base_code in self._checked
                        else Qt.CheckState.Unchecked
                    )
                if col == 3:
                    item.setForeground(QBrush(QColor(_STATE_COLORS[shot.state])))
                item.setBackground(tint)
                self.table.setItem(row, col, item)
        self.table.blockSignals(False)
        self._update_checked_label()

    # ----- multi-select checkboxes ----------------------------------------
    def _on_item_changed(self, item):
        """Track a row's checkbox toggle in the set of checked shot codes."""
        if item.column() != 0:
            return
        row = item.row()
        if not (0 <= row < len(self.shots)):
            return
        code = self._visible[row].base_code
        if item.checkState() == Qt.CheckState.Checked:
            self._checked.add(code)
        else:
            self._checked.discard(code)
        self._update_checked_label()
        self._on_selection_changed()

    def _checked_shots(self) -> List[Shot]:
        """Return the shots whose checkboxes are ticked."""
        return [s for s in self.shots if s.base_code in self._checked]

    def _check_all(self, checked: bool):
        """Tick or un-tick every currently visible (filtered) row."""
        # Operate on the currently visible (filtered) rows.
        codes = {s.base_code for s in self._visible}
        if checked:
            self._checked |= codes
        else:
            self._checked -= codes
        self._populate_table()
        self._on_selection_changed()

    def _check_queued(self):
        """Tick every visible shot that is queued in Notion."""
        self._checked |= {
            s.base_code for s in self._visible if s.state == ShotState.QUEUED
        }
        self._populate_table()
        self._on_selection_changed()

    def _update_checked_label(self):
        """Update the "N checked" label from the current selection."""
        self.checked_label.setText(f"{len(self._checked)} checked")

    def _selected_row(self) -> int:
        """Return the highlighted table row index, or ``-1`` if none."""
        rows = self.table.selectionModel().selectedRows()
        return rows[0].row() if rows else -1

    def _on_selection_changed(self):
        """Enable the Run / Render actions when there is a checked or highlighted target."""
        has_target = bool(self._checked) or 0 <= self._selected_row() < len(self._visible)
        self.run_action.setEnabled(has_target)
        self.edit_action.setEnabled(has_target)

    def _table_menu(self, pos):
        """Show the right-click context menu for the shot under *pos*."""
        row = self._selected_row()
        if not (0 <= row < len(self._visible)):
            return
        shot = self._visible[row]
        menu = QMenu(self)
        mark = menu.addAction(
            "Unmark needs-processing" if shot.marked_needs_processing
            else "Mark needs-processing (this session)"
        )
        run = menu.addAction("Run pipeline on this shot")
        chosen = menu.exec(self.table.viewport().mapToGlobal(pos))
        if chosen == mark:
            shot.marked_needs_processing = not shot.marked_needs_processing
            self._populate_table()
            self.table.selectRow(row)
        elif chosen == run:
            self.on_run_selected()

    def on_run_selected(self):
        """Run the pipeline on the checked shots (or the highlighted row)."""
        # Checked shots take priority; otherwise fall back to the highlighted row.
        targets = self._checked_shots()
        if not targets:
            row = self._selected_row()
            if 0 <= row < len(self._visible):
                targets = [self._visible[row]]
        if not targets:
            return
        if self._pipe_worker and self._pipe_worker.isRunning():
            QMessageBox.information(self, APP_NAME, "A pipeline run is already in progress.")
            return
        root = self._project_root()
        if root is None:
            QMessageBox.information(
                self, APP_NAME, "Set the project root before running the pipeline."
            )
            return

        if not self.config.dry_run:
            preview = ", ".join(s.display_name for s in targets[:6])
            if len(targets) > 6:
                preview += f", … (+{len(targets) - 6} more)"
            confirm = QMessageBox.question(
                self,
                "Run pipeline (LIVE)",
                f"Run the LIVE pipeline on {len(targets)} shot(s)?\n\n{preview}\n\n"
                "This will drive Photoshop and After Effects and write files.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if confirm != QMessageBox.StandardButton.Yes:
                return

        self.run_action.setEnabled(False)
        self.edit_action.setEnabled(False)
        self.scan_action.setEnabled(False)
        self.log(f"Running pipeline on {len(targets)} shot(s)…")
        self._pipe_worker = PipelineWorker(targets, root, self._bg_library(), self.config, self)
        self._pipe_worker.message.connect(self.log)
        self._pipe_worker.finished_ok.connect(self._on_pipeline_done)
        self._pipe_worker.start()

    def _on_pipeline_done(self, results):
        """Slot: log the per-shot pipeline outcomes and re-enable the controls."""
        self.run_action.setEnabled(True)
        self.edit_action.setEnabled(True)
        self.scan_action.setEnabled(True)
        if not isinstance(results, list):
            results = [results]
        ok = 0
        for r in results:
            if r.error:
                self.log(f"RESULT {r.shot}: FAILED — {r.error}")
            elif r.skipped:
                self.log(f"RESULT {r.shot}: skipped (already done).")
                ok += 1
            else:
                ok += 1
                self.log(f"RESULT {r.shot}: OK — {len(r.psds)} PSD(s)"
                         + (f", aep {r.aep.name}" if r.aep else " (dry run, no .aep written)"))
            for w in r.warnings:
                self.log(f"    · {w}")
        if len(results) > 1:
            self.log(f"Batch complete: {ok}/{len(results)} ok, "
                     f"{sum(1 for r in results if r.error)} failed.")
        # Clear checks and refresh so newly-written .aep files flip to Done.
        self._checked.clear()
        if not self.config.dry_run and any(r.aep for r in results):
            self.on_scan()
        else:
            self._apply_sort()

    def on_render_for_edit(self):
        """Run the edit-export flow for the checked shots (or the highlighted row).

        The full issue-#11 flow: render each shot's main comp to an MP4, import
        the rendered MP4s into the rough-cut Premiere project's footage bin, and
        place them onto a duplicated sequence at their shot-code markers.
        Honours Dry Run (plan-only). Shots not flagged ``READY FOR EDIT`` in
        Notion are skipped with a warning. When no Edit folder is configured the
        render still runs but the Premiere steps are skipped.
        """
        targets = self._checked_shots()
        if not targets:
            row = self._selected_row()
            if 0 <= row < len(self._visible):
                targets = [self._visible[row]]
        if not targets:
            return
        if self._edit_worker and self._edit_worker.isRunning():
            QMessageBox.information(self, APP_NAME, "An edit render is already in progress.")
            return

        proj = self._active()
        edit_folder = (
            Path(proj.edit_folder_path) if proj and proj.edit_folder_path else None
        )

        not_ready = [s for s in targets if not s.ready_for_edit]
        if not_ready:
            preview = ", ".join(s.display_name for s in not_ready[:6])
            self.log(
                f"Note: {len(not_ready)} shot(s) not flagged "
                f"{DEFAULT_PROFILE.notion.edit_ready_status_prop} will be skipped: {preview}"
            )
        if edit_folder is None:
            self.log(
                "Note: no Edit folder configured — the Premiere import and "
                "placement steps will be skipped. Set it in Manage Projects."
            )

        if not self.config.dry_run:
            preview = ", ".join(s.display_name for s in targets[:6])
            if len(targets) > 6:
                preview += f", … (+{len(targets) - 6} more)"
            premiere_note = (
                "\n\nThis will drive After Effects (writing MP4s to Exports/)"
                + (
                    " and Premiere (importing the clips and placing them on a new "
                    "sequence)."
                    if edit_folder is not None
                    else "; no Edit folder is set, so Premiere steps are skipped."
                )
            )
            confirm = QMessageBox.question(
                self,
                "Render for Edit (LIVE)",
                f"Export {len(targets)} shot(s) to the edit?\n\n{preview}{premiere_note}",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if confirm != QMessageBox.StandardButton.Yes:
                return

        self.run_action.setEnabled(False)
        self.edit_action.setEnabled(False)
        self.scan_action.setEnabled(False)
        self.log(
            f"Exporting {len(targets)} shot(s) to the edit "
            f"as {self.codec_combo.currentText()}…"
        )
        self._edit_worker = EditExportWorker(
            targets, edit_folder, self.config, self, codec=self._selected_codec()
        )
        self._edit_worker.message.connect(self.log)
        self._edit_worker.finished_ok.connect(self._on_edit_export_done)
        self._edit_worker.start()

    def _on_edit_export_done(self, summary):
        """Slot: log the render/import/placement outcomes and re-enable controls."""
        self.run_action.setEnabled(True)
        self.edit_action.setEnabled(True)
        self.scan_action.setEnabled(True)
        dry = " (dry run)" if self.config.dry_run else ""
        exports = summary.exports
        ok = 0
        for r in exports:
            if r.error:
                self.log(f"RESULT {r.shot}: FAILED — {r.error}")
            elif r.skipped:
                self.log(f"RESULT {r.shot}: skipped (not ready for edit).")
            else:
                ok += 1
                mp4 = r.mp4.name if r.mp4 else "(none)"
                self.log(
                    f"RESULT {r.shot}: OK — {mp4}"
                    + (" (dry run, not rendered)" if self.config.dry_run else "")
                )
            for w in r.warnings:
                self.log(f"    · {w}")
        if len(exports) > 1:
            self.log(f"Edit render complete: {ok}/{len(exports)} ok, "
                     f"{sum(1 for r in exports if r.error)} failed.")

        for imp in summary.imports:
            if imp.error:
                self.log(f"IMPORT {imp.mp4}: FAILED — {imp.error}")
            else:
                self.log(f"IMPORT {imp.mp4}: OK{dry}")
            for w in imp.warnings:
                self.log(f"    · {w}")

        place = summary.placement
        if place is not None:
            if place.error:
                self.log(f"PLACE: FAILED — {place.error}")
            else:
                self.log(f"PLACE: OK — {place.count} clip(s){dry}")
            for w in place.warnings:
                self.log(f"    · {w}")
