"""Everything specific to one production, in one object.

The single biggest lesson from the first app was that project-specific values
belong in one dataclass rather than scattered through the logic. This file is
that idea carried further: it also describes the *pipeline stages* -- how a
Notion status column, a folder inside a shot, a file type, and a DCC app all
line up -- which is what lets the scaffold / organise / sync rules be generic.

Add a production by adding another :class:`ProductionProfile` instance.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional

# --- DCC app identifiers --------------------------------------------------
APP_TVPAINT = "tvpaint"
APP_PHOTOSHOP = "photoshop"
APP_AFTEREFFECTS = "aftereffects"
APP_HARMONY = "harmony"
APP_PREMIERE = "premiere"
APP_ILLUSTRATOR = "illustrator"
APP_NONE = ""


@dataclass
class Stage:
    """One production stage: a Notion column tied to a folder and a file type."""

    key: str                                  # internal id, e.g. "rough"
    label: str                                # human label for the UI
    notion_prop: str                          # status column in the tracker
    folder: str                               # subfolder inside the shot
    app: str = APP_NONE                       # which DCC owns this stage
    evidence_ext: List[str] = field(default_factory=list)
    name_tag: str = ""                        # tag used in canonical filenames
    # Whether disk evidence may drive a proposed Notion status change. Gate
    # columns like "READY FOR COMP" are human decisions -- never derived.
    derive_from_disk: bool = True
    # A stage whose evidence lives in a nested per-asset folder (frames).
    nested_assets: bool = False


@dataclass
class StatusValues:
    """The status vocabulary shared by every status column in the tracker."""

    not_started: str = "Not started"
    in_progress: str = "In progress"
    done: str = "Done"
    # Values that mean "this stage does not apply" -- never auto-changed.
    terminal: List[str] = field(default_factory=lambda: ["CUT", "N/A"])


@dataclass
class NotionFieldMap:
    """Names of the Notion properties this profile reads shot metadata from."""

    shot_prop: str = "Shot#"
    bg_prop: str = "BG"
    bg_animated_prop: str = "BG_animation"
    detail_prop: str = "Detail"
    length_prop: str = "LENGTH"
    timecode_prop: str = "TIMECODE"
    bg_separator: str = ","
    shot_regex: str = r"^(?:SH[_-])?(?P<base>[A-Za-z]\d{5})(?P<asset>[A-Za-z])?$"


@dataclass
class ProductionProfile:
    """All conventions for one production."""

    name: str = "Lizards"
    project_token: str = "LIZARDS"            # filename prefix

    # --- where things live ------------------------------------------------
    shots_subpath: str = "01_ANIMATION/LIZARDS_SHOTS"
    bg_library_subpath: str = "04_ASSETS/01_STILLS/02_BG"
    templates_subpath: str = "04_ASSETS"
    shot_folder_template: str = "SH_{code}"
    shot_folder_regex: str = r"^SH_(?P<code>[A-Za-z]\d{5})$"
    shot_prefix: str = "SH_"

    # --- the shot tree ----------------------------------------------------
    # Order matters: this is the order folders are created and listed.
    shot_folders: List[str] = field(
        default_factory=lambda: [
            "1_Layout",
            "2_Rough Animation",
            "3_Cleanup Animation",
            "4_Color Animation",
            "5_Composite",
            "BGs",
            "Exports",
            "Media",
            "Renders",
            "Misc",
        ]
    )

    # --- stages -----------------------------------------------------------
    stages: List[Stage] = field(
        default_factory=lambda: [
            Stage("layout", "Layout", "LAYOUT", "1_Layout",
                  APP_TVPAINT, [".tvpp"], name_tag="ANIMATIC"),
            Stage("rough", "Rough", "ROUGH", "2_Rough Animation",
                  APP_TVPAINT, [".tvpp"]),
            Stage("clean", "Cleanup", "CLEAN", "3_Cleanup Animation",
                  APP_TVPAINT, [".tvpp", ".xstage"]),
            Stage("paint", "Colour", "PAINT", "4_Color Animation",
                  APP_PHOTOSHOP, [".tif", ".tiff", ".png", ".jpg", ".jpeg", ".psd"],
                  nested_assets=True),
            Stage("comp", "AE comp", "AE_COMP", "5_Composite",
                  APP_AFTEREFFECTS, [".aep"]),
            Stage("bg_rough", "BG rough", "BG_ROUGH", "BGs",
                  APP_PHOTOSHOP, [".psd", ".png", ".tif", ".jpg"]),
            Stage("bg_paint", "BG paint", "BG_PAINT", "BGs",
                  APP_PHOTOSHOP, [".psd", ".png", ".tif", ".jpg"],
                  derive_from_disk=False),
            # Gates: human decisions, shown but never auto-derived.
            Stage("ready_psd", "Ready for PSD", "READY FOR PSD", "4_Color Animation",
                  APP_NONE, [], derive_from_disk=False),
            Stage("ready_comp", "Ready for comp", "READY FOR COMP", "5_Composite",
                  APP_NONE, [], derive_from_disk=False),
            Stage("edit", "Edit", "EDIT", "Exports",
                  APP_PREMIERE, [".mp4", ".mov"], derive_from_disk=False),
        ]
    )

    status: StatusValues = field(default_factory=StatusValues)
    notion: NotionFieldMap = field(default_factory=NotionFieldMap)

    # Filename templates that override the generic canonical form, by stage
    # key. The comp entry matches what the roto/assembly app already writes,
    # so the two apps agree on one name for the same file.
    stage_name_templates: Dict[str, str] = field(
        default_factory=lambda: {"comp": "SH_{code}.aep"}
    )

    # Extensions safe to rename: container/deliverable files that other
    # project files do not reference by path. PSDs, TIFFs and frame sequences
    # are deliberately absent -- renaming one breaks the link inside every
    # .aep that imported it.
    renameable_extensions: List[str] = field(
        default_factory=lambda: [".aep", ".tvpp", ".mp4", ".mov", ".pdf"]
    )

    # --- file routing (organise) -----------------------------------------
    # Where a loose file belongs, by extension, when nothing better is known.
    # Only used for high-confidence routing; anything ambiguous is reported
    # rather than moved.
    default_routes: Dict[str, str] = field(
        default_factory=lambda: {
            ".aep": "5_Composite",
            ".tvpp": "2_Rough Animation",
            ".psd": "4_Color Animation",
            ".mp4": "Exports",
            ".mov": "Exports",
        }
    )
    # Reference material that arrives from the edit, not from a stage.
    media_extensions: List[str] = field(
        default_factory=lambda: [".mp4", ".mov", ".jpg", ".jpeg", ".gif"]
    )

    # --- noise ------------------------------------------------------------
    ignore_names: List[str] = field(
        default_factory=lambda: [".DS_Store", "Icon\r", "Icon", "Thumbs.db"]
    )
    ignore_dir_suffixes: List[str] = field(
        default_factory=lambda: ["_tvpp_backup", ".tmp"]
    )
    ignore_dir_names: List[str] = field(
        default_factory=lambda: [
            "Adobe After Effects Auto-Save",
            "Adobe Premiere Pro Auto-Save",
            "Auto-Save",
        ]
    )

    # --- app targets ------------------------------------------------------
    # These name a preferred release but are not a hard version lock: pass them
    # through ``animprod_core.dcc.apps.resolve_app_name`` at the point an app is
    # launched or scripted. It honours the exact name when that bundle is
    # installed and otherwise falls back to the newest matching bundle present.
    # Set an explicit year here only to pin one. Photoshop and After Effects
    # are resolved this way on their live ExtendScript run paths today;
    # Premiere has no launch path yet but is resolved identically wherever it
    # is used, so no year is baked into the code.
    photoshop_app_name: str = "Adobe Photoshop 2026"
    aftereffects_app_name: str = "Adobe After Effects 2026"
    illustrator_app_name: str = "Adobe Illustrator 2026"
    premiere_app_name: str = "Adobe Premiere Pro 2026"
    tvpaint_app_name: str = "TVPaint Animation 11.7 Std"
    harmony_app_name: str = "Toon Boom Harmony 24 Advanced"

    # --- template files used when scaffolding a new shot ------------------
    # Relative to the project root. Missing templates are reported, not fatal.
    templates: Dict[str, str] = field(
        default_factory=lambda: {
            "aep": "04_ASSETS/LIZARDS_AE_STRUCTURE.aep",
        }
    )

    # ----- helpers --------------------------------------------------------
    def stage_by_key(self, key: str) -> Optional[Stage]:
        """Return the stage with the given *key*, or ``None``."""
        return next((s for s in self.stages if s.key == key), None)

    def stage_by_prop(self, prop: str) -> Optional[Stage]:
        """Return the stage mapped to Notion property *prop*, or ``None``."""
        return next((s for s in self.stages if s.notion_prop == prop), None)

    def stages_for_folder(self, folder: str) -> List[Stage]:
        """Return every stage that lives in *folder*."""
        return [s for s in self.stages if s.folder == folder]

    def derivable_stages(self) -> List[Stage]:
        """Stages whose status can be inferred from files on disk."""
        return [s for s in self.stages if s.derive_from_disk and s.evidence_ext]

    def shot_folder_name(self, code: str) -> str:
        """Folder name for shot *code* per this profile's template."""
        return self.shot_folder_template.format(code=code)

    def is_ignored_file(self, name: str) -> bool:
        """Whether a file named *name* should be ignored while scanning."""
        return name in self.ignore_names or name.startswith("._")

    def is_ignored_dir(self, name: str) -> bool:
        """Whether a directory named *name* should be ignored while scanning."""
        if name in self.ignore_dir_names or name in self.ignore_names:
            return True
        return any(name.endswith(suffix) for suffix in self.ignore_dir_suffixes)


LIZARDS = ProductionProfile()
PROFILES: Dict[str, ProductionProfile] = {LIZARDS.name: LIZARDS}
DEFAULT_PROFILE = LIZARDS
