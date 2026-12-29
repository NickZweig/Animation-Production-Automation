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
    """Headless engine for scanning, planning and applying changes to a project.

    This is the documented entry point for using the project as a library (see
    :meth:`open`). It performs no UI and prints nothing of its own; progress is
    reported through the optional ``log`` callback, and :meth:`apply` never
    changes anything unless called with ``dry_run=False``.
    """

    def __init__(self, config: Optional[CoreConfig] = None, log: Optional[Logger] = None):
        """Create an engine from a config and an optional progress logger.

        Parameters
        ----------
        config : CoreConfig, optional
            Settings to use; loaded from disk for ``prod_manager`` if omitted.
        log : callable, optional
            Receives human-readable progress lines; silent if omitted.
        """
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

    @classmethod
    def open(
        cls,
        project_root: str,
        *,
        notion_token: str = "",
        database_id: Optional[str] = None,
        dry_run: bool = True,
        profile_name: Optional[str] = None,
        log: Optional[Logger] = None,
    ) -> "ProdManager":
        """Create a manager for a project from explicit settings (no stored config).

        Unlike the default constructor, this never reads or writes the user's
        ``~/.animprod`` config file, which makes it the convenient entry point
        for programmatic/library use.

        Parameters
        ----------
        project_root : str
            Path to the production root folder to operate on.
        notion_token : str, optional
            Notion integration token; omit to work from the filesystem only
            (the ``NOTION_TOKEN`` environment variable is still honoured).
        database_id : str, optional
            Notion tracker database id or URL; defaults to the built-in id.
        dry_run : bool, optional
            Default execution mode (``True`` means :meth:`apply` previews only
            unless overridden per call).
        profile_name : str, optional
            Production profile to use; defaults to the config default.
        log : callable, optional
            Receives human-readable progress lines; silent if omitted.

        Returns
        -------
        ProdManager
            A ready-to-use engine; call :meth:`refresh` or a ``plan_*`` method.
        """
        config = CoreConfig(
            app_id="prod_manager",
            project_root=project_root,
            notion_token=notion_token,
            dry_run=dry_run,
        )
        if database_id is not None:
            config.notion_database_id = database_id
        if profile_name is not None:
            config.profile_name = profile_name
        return cls(config=config, log=log)

    # ----- connections ----------------------------------------------------
    @property
    def client(self) -> Optional[NotionClient]:
        """Lazily-built Notion client, or ``None`` if no token is configured."""
        if self._client is None and self.config.has_notion_token():
            self._client = NotionClient(
                self.config.resolved_notion_token(), self.config.notion_database_id
            )
        return self._client

    def reset_client(self) -> None:
        """Drop the cached Notion client (e.g. after the token changes)."""
        self._client = None
        self.notion_error = ""

    # ----- refresh --------------------------------------------------------
    def refresh(self, with_notion: bool = True) -> Dict[str, ShotState]:
        """Rescan the project (and optionally Notion) and rebuild shot states.

        Parameters
        ----------
        with_notion : bool, optional
            Also fetch tracker rows from Notion; set ``False`` to work offline.

        Returns
        -------
        dict of str to ShotState
            The rebuilt per-shot states, keyed by shot code.

        Raises
        ------
        ValueError
            If no project folder is configured.
        """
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
        """Scan the project if it has not been scanned yet."""
        if self.scan is None:
            self.refresh()

    # ----- plans ----------------------------------------------------------
    def plan_create(self, seed_templates: bool = False, only: Optional[List[str]] = None) -> Plan:
        """Propose the folders (and optional template files) to create.

        Parameters
        ----------
        seed_templates : bool, optional
            Also propose seeding template files.
        only : list of str, optional
            Limit the plan to these shot codes.

        Returns
        -------
        Plan
            The scaffold plan.
        """
        self.ensure_scanned()
        assert self.scan is not None  # ensure_scanned populates it
        return plan_scaffold(self.states, self.scan, self.profile, seed_templates, only)

    def plan_organise(self, rename: bool = True, only: Optional[List[str]] = None) -> Plan:
        """Propose moves/renames that tidy files into the right folders.

        Parameters
        ----------
        rename : bool, optional
            Include rename proposals as well as moves.
        only : list of str, optional
            Limit the plan to these shot codes.

        Returns
        -------
        Plan
            The organise plan.
        """
        self.ensure_scanned()
        assert self.scan is not None  # ensure_scanned populates it
        return plan_organize(self.scan, self.profile, rename, only)

    def plan_update(self, only: Optional[List[str]] = None) -> Plan:
        """Propose tracker-status updates derived from what is on disk.

        Parameters
        ----------
        only : list of str, optional
            Limit the plan to these shot codes.

        Returns
        -------
        Plan
            The sync plan, or a warning-only plan if no tracker rows loaded.
        """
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
        """Build the executor registry (file ops, plus Notion if a token is set)."""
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
