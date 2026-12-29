"""The app's engine: scan, plan, apply. No UI, no I/O prompts.

Both the CLI and the GUI drive this class, which keeps the safety contract in
exactly one place -- plans are built here, and :meth:`apply` refuses to do
anything unless it is handed ``dry_run=False`` explicitly.
"""

from __future__ import annotations

from typing import Callable, Dict, List, Optional

from animprod_core.config import CoreConfig
from animprod_core.fsops import register_file_executors
from animprod_core.notion import NotionClient, NotionError, NotionRow
from animprod_core.plan import ApplyReport, ExecutorRegistry, Plan, apply_plan
from animprod_core.profiles import PROFILES, ProductionProfile
from animprod_core.scan import ProjectScan, scan_project

from .rules.organize import plan_organize
from .rules.scaffold import plan_scaffold
from .rules.sync import plan_sync
from .state import ShotState, build_states

Logger = Callable[[str], None]


class ProdManager:
    def __init__(self, config: Optional[CoreConfig] = None, log: Optional[Logger] = None):
        self.config = config or CoreConfig.load("prod_manager")
        self.profile: ProductionProfile = PROFILES.get(
            self.config.profile_name, next(iter(PROFILES.values()))
        )
        self.log: Logger = log or (lambda message: None)
        self.scan: Optional[ProjectScan] = None
        self.rows: List[NotionRow] = []
        self.states: Dict[str, ShotState] = {}
        self._client: Optional[NotionClient] = None
        self.notion_error: str = ""

    # ----- connections ----------------------------------------------------
    @property
    def client(self) -> Optional[NotionClient]:
        if self._client is None and self.config.has_notion_token():
            self._client = NotionClient(
                self.config.resolved_notion_token(), self.config.notion_database_id
            )
        return self._client

    def reset_client(self) -> None:
        self._client = None
        self.notion_error = ""

    # ----- refresh --------------------------------------------------------
    def refresh(self, with_notion: bool = True) -> Dict[str, ShotState]:
        root = self.config.project_root_path()
        if root is None:
            raise ValueError("No project folder selected.")
        self.log(f"Scanning {root} ...")
        self.scan = scan_project(root, self.profile)
        self.log(f"Found {len(self.scan.shots)} shot folder(s) in {self.scan.shots_root}.")

        self.rows = []
        self.notion_error = ""
        if with_notion:
            client = self.client
            if client is None:
                self.notion_error = "No Notion token configured."
                self.log(self.notion_error)
            else:
                try:
                    self.rows = client.fetch_rows(
                        self.profile.notion.shot_prop, self.profile.notion.shot_regex
                    )
                    self.log(f"Read {len(self.rows)} tracker row(s) from Notion.")
                except NotionError as exc:
                    self.notion_error = str(exc)
                    self.log(f"Notion unavailable: {exc}")

        self.states = build_states(self.scan, self.rows, self.profile)
        return self.states

    def ensure_scanned(self) -> None:
        if self.scan is None:
            self.refresh()

    # ----- plans ----------------------------------------------------------
    def plan_create(self, seed_templates: bool = False, only: Optional[List[str]] = None) -> Plan:
        self.ensure_scanned()
        assert self.scan is not None  # ensure_scanned populates it
        return plan_scaffold(self.states, self.scan, self.profile, seed_templates, only)

    def plan_organise(self, rename: bool = True, only: Optional[List[str]] = None) -> Plan:
        self.ensure_scanned()
        assert self.scan is not None  # ensure_scanned populates it
        return plan_organize(self.scan, self.profile, rename, only)

    def plan_update(self, only: Optional[List[str]] = None) -> Plan:
        self.ensure_scanned()
        if not self.rows:
            plan = Plan()
            plan.warn(self.notion_error or "No tracker rows loaded; nothing to update.")
            return plan
        return plan_sync(self.states, self.profile, self.client, only)

    def plan_all(self, seed_templates: bool = False, rename: bool = True,
                 only: Optional[List[str]] = None) -> Plan:
        """One combined plan, in dependency order: create, organise, update."""
        combined = Plan()
        for plan in (self.plan_create(seed_templates, only),
                     self.plan_organise(rename, only),
                     self.plan_update(only)):
            combined.extend(plan.actions)
            combined.warnings.extend(plan.warnings)
            combined.notes.extend(plan.notes)
        return combined

    # ----- apply ----------------------------------------------------------
    def build_registry(self) -> ExecutorRegistry:
        registry = register_file_executors(ExecutorRegistry())
        client = self.client
        if client is not None:
            from animprod_core.notion import register_notion_executor
            register_notion_executor(
                registry, client, self.config.notion_write_allowlist or []
            )
        return registry

    def apply(self, plan: Plan, dry_run: Optional[bool] = None) -> ApplyReport:
        """Execute the selected actions. Dry run unless told otherwise."""
        effective = self.config.dry_run if dry_run is None else dry_run
        return apply_plan(
            plan,
            self.build_registry(),
            dry_run=effective,
            journal_dir=self.config.journal_dir(),
            log=self.log,
        )

    # ----- summaries ------------------------------------------------------
    def summary_rows(self) -> List[Dict[str, object]]:
        """Flat per-shot summary for the table view."""
        out: List[Dict[str, object]] = []
        for code in sorted(self.states):
            state = self.states[code]
            row: Dict[str, object] = {
                "code": code,
                "origin": state.origin,
                "path": str(state.path) if state.path else "",
                "title": state.row.title if state.row else "",
            }
            for stage in self.profile.stages:
                stage_state = state.stage(stage.key)
                row[stage.key] = {
                    "notion": stage_state.notion_value if stage_state else None,
                    "files": len(stage_state.files) if stage_state else 0,
                    "evidence": stage_state.evidence if stage_state else "none",
                }
            out.append(row)
        return out
