"""Project-specific configuration, kept isolated from app logic.

Multi-project support is deferred, but every value that is specific to the
"Lizards" project (naming patterns, subfolder names, AE bin mapping, version
formats, Adobe app/action names) lives here rather than being hardcoded inline.
To support another project later, add another ``ProjectProfile`` instance.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List


@dataclass
class NotionFieldMap:
    """Names/values of the Notion columns the app reads (read-only).

    Kept here so a schema change is a one-line edit, not a code hunt.
    """

    shot_prop: str = "Shot#"
    bg_prop: str = "BG"
    # Checkbox column flagging an animated BG (skip static BG import). If this
    # column doesn't exist yet, the app treats every BG as static.
    bg_animated_prop: str = "BG_animation"
    # Status column + value that queues a shot for processing.
    queue_status_prop: str = "READY FOR COMP"
    queue_ready_value: str = "Done"
    # AE compositing status column (drives the "Done" comp status).
    ae_comp_prop: str = "AE_COMP"
    # Status column + value that marks a shot ready to export into the edit
    # (the trigger for the Premiere edit-export process, issue #11). Separate
    # from the comp queue above: a shot is composited first, then flagged here.
    edit_ready_status_prop: str = "READY FOR EDIT"
    edit_ready_value: str = "Done"
    # BG cells may list several BGs (e.g. "BG_27A, BG_27B").
    bg_separator: str = ","
    # Shot# parsing: optional SH_ prefix, 5-digit base, optional asset letter.
    shot_regex: str = r"^(?:SH[_-])?(?P<base>[A-Za-z]\d{5})(?P<asset>[A-Za-z])?$"


@dataclass
class ProjectProfile:
    """All values that are specific to one project's conventions."""

    name: str = "Lizards"

    # --- Where shots live -------------------------------------------------
    # Relative to the selected project root. If the selected folder already
    # contains SH_* folders directly, this is ignored (see scanner).
    shots_subpath: str = "01_ANIMATION/LIZARDS_SHOTS"

    # Shot folder name <-> shot code.
    #   This project:   SH_A00006   (SH_ + letter + 5 digits)
    #   Future default: SH00006_    (SH + 5-digit zero-padded + underscore)
    shot_folder_regex: str = r"^SH_(?P<code>[A-Za-z]\d{5})$"
    shot_folder_template: str = "SH_{code}"

    # Shot code with optional per-asset letter suffix: A00006, A00006A ...
    shot_code_regex: str = r"^(?P<base>[A-Za-z]\d{5})(?P<asset>[A-Za-z])?$"

    # --- Subfolders inside a shot ----------------------------------------
    roto_source_subfolder: str = "4_Color Animation"
    composite_subfolder: str = "5_Composite"
    exports_subfolder: str = "Exports"
    media_subfolder: str = "Media"

    # --- File types -------------------------------------------------------
    # Frame types by preference, highest first. Within a single asset subfolder,
    # only the highest-preference tier that is present is used as frames; lower
    # tiers are ignored (e.g. TIFF+PNG+JPEG -> TIFF only).
    frame_extension_priority: List[List[str]] = field(
        default_factory=lambda: [[".tif", ".tiff"], [".png"], [".jpg", ".jpeg"]]
    )

    def all_frame_extensions(self) -> List[str]:
        """Flat list of every accepted frame extension (across all tiers)."""
        return [ext for tier in self.frame_extension_priority for ext in tier]

    # --- Versioning -------------------------------------------------------
    # Exports use lowercase vNNN; BGs use uppercase VNNN. Both are matched
    # case-insensitively here and the HIGHEST version always wins. The BG
    # library in this project also uses a trailing "<version><initials>"
    # form (e.g. LIZARDS_BG_12_01NZ.tif), so the BG matcher is permissive.
    exports_version_regex: str = r"[vV](?P<n>\d{1,4})"
    bg_version_regex: str = r"[vV](?P<n>\d{1,4})|_(?P<n2>\d{2})[A-Za-z]{0,4}\."

    # --- After Effects ----------------------------------------------------
    # Path to the existing template .aep (bins already built). Resolved
    # relative to the project root if not absolute; overridable in settings.
    ae_template_relpath: str = "04_ASSETS/LIZARDS_AE_STRUCTURE.aep"

    # Import target bins inside the template (slash-separated bin path).
    ae_bin_bg: str = "03_ASSETS/02_STILLS"
    ae_bin_roto: str = "03_ASSETS/01_PS"
    ae_bin_ref: str = "04_REF"

    # Final .aep filename saved into 5_Composite. {code} = base shot code.
    composite_aep_template: str = "SH_{code}.aep"

    # --- Edit export (issue #11) -----------------------------------------
    # The main comp to render for the edit lives in this top-level folder of
    # the AE project. The render picks the comp in this folder whose name
    # contains the shot code, else the first comp in the folder.
    ae_main_comp_folder: str = "01_Animation"
    # Output-module template applied when rendering the edit MP4. Empty leaves
    # the comp's existing output module untouched. The name must match a
    # template present in the target After Effects install.
    ae_edit_output_module: str = "H.264 - Match Render Settings - 15 Mbps"
    # Rendered MP4 lands in the shot's Exports folder (``exports_subfolder``),
    # versioned. {code} = base shot code, {version} = next free version.
    edit_mp4_template: str = "SH_{code}_V{version:02d}.mp4"
    # Version pattern for existing edit MP4s, used to pick the next version.
    edit_mp4_version_regex: str = r"[vV](?P<n>\d{1,4})"
    # Name of the top-level bin in the Premiere rough-cut project that rendered
    # edit MP4s are imported into (created if missing). The import is
    # idempotent: a clip with the same file path already in the bin is skipped.
    premiere_footage_bin: str = "01_FOOTAGE"
    # Placement (step 4): each run duplicates the top/reference sequence into a
    # new versioned sequence and overwrites each shot's clip onto a video track
    # at the sequence marker whose NAME equals the shot code.
    #   - track index is 0-based: 0 == V1.
    #   - the new sequence is named "<reference> <suffix> v##" (next free ##).
    premiere_edit_track_index: int = 0
    premiere_edit_sequence_suffix: str = "EDIT"

    # --- Photoshop action -------------------------------------------------
    ps_action_set: str = "LIZARDS"
    ps_action_name: str = "LIZARDS_V05"
    ps_action_atn_relpath: str = "04_ASSETS/LIZARDS_V05.atn"
    # PSD saved into each asset subfolder, named to match it. {asset} = full
    # lettered asset code (e.g. A00006A).
    roto_psd_template: str = "{asset}.psd"

    # BG library is now organized as one subfolder per BG (named to match the
    # Notion BG value, e.g. 02_BG/BG_08/). Before AE import, the highest-version
    # BG image is saved as a PSD in that same folder, named after the BG.
    bg_psd_template: str = "{bg}.psd"

    # --- Adobe app targets (for osascript / ExtendScript) -----------------
    # Not a hard version lock: the run path resolves these through
    # ``animprod_core.dcc.apps.resolve_app_name``, falling back to the newest
    # installed matching bundle when the exact name below is not present.
    photoshop_app_name: str = "Adobe Photoshop 2026"
    aftereffects_app_name: str = "Adobe After Effects 2026"
    # Premiere is launched (not scripted) to hand an editor the shot's exports.
    premiere_app_name: str = "Adobe Premiere Pro 2026"

    # --- Notion field mapping ---------------------------------------------
    notion: NotionFieldMap = field(default_factory=NotionFieldMap)


# The single active profile for now.
DEFAULT_PROFILE = ProjectProfile()
