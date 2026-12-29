"""Per-shot pipeline orchestration.

Runs manually per shot (never automatically). Idempotent across runs: an
existing .aep in 5_Composite means the shot is skipped. When ``dry_run`` is
set, no Adobe scripting happens — the pipeline only logs what it would do.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, List, Optional

from . import bg_library
from .adobe import aftereffects as ae
from .adobe import photoshop_roto as roto
from .models import Shot
from .project_profile import DEFAULT_PROFILE, ProjectProfile
from .versioning import highest_version

LogFn = Callable[[str], None]


@dataclass
class PipelineResult:
    """Outcome of running the pipeline on one shot: artefacts and any errors."""

    shot: str
    skipped: bool = False
    success: bool = False
    psds: List[Path] = field(default_factory=list)
    aep: Optional[Path] = None
    warnings: List[str] = field(default_factory=list)
    error: Optional[str] = None


def _template_path(
    project_root: Path, config_override: str, profile: ProjectProfile
) -> Path:
    """Resolve the AE template path: the override if set, else the profile default."""
    if config_override:
        return Path(config_override)
    return project_root / profile.ae_template_relpath


def run_pipeline(
    shot: Shot,
    project_root: Path,
    bg_library_path: Optional[Path],
    ae_template_override: str = "",
    dry_run: bool = True,
    profile: ProjectProfile = DEFAULT_PROFILE,
    log: LogFn = print,
    *,
    roto_enabled: bool = True,
    bg_to_psd_enabled: bool = True,
    ae_assembly_enabled: bool = True,
) -> PipelineResult:
    """Run the roto -> BG-to-PSD -> AE-assembly pipeline for one shot.

    Idempotent and dry-run by default: with ``dry_run=True`` it only logs what
    it would do. Each stage can be turned off via its ``*_enabled`` flag.

    Parameters
    ----------
    shot : Shot
        The shot to process.
    project_root : Path
        The production root the shot lives under.
    bg_library_path : Path or None
        Root of the shared BG library, if available.
    ae_template_override : str, optional
        Explicit AE template path; falls back to the profile default.
    dry_run : bool, optional
        Log actions without running Adobe scripting.
    profile : ProjectProfile, optional
        The project profile to use.
    log : callable, optional
        Receives progress lines.
    roto_enabled, bg_to_psd_enabled, ae_assembly_enabled : bool, optional
        Enable or skip each pipeline stage.

    Returns
    -------
    PipelineResult
        What was produced (PSDs, the AEP) plus any warnings or error.
    """
    result = PipelineResult(shot=shot.display_name)
    tag = "[DRY RUN] " if dry_run else ""
    log(f"{tag}=== {shot.display_name} ({shot.base_code}) ===")

    # 1) Already processed?
    if shot.has_aep:
        log(f"  SKIP: existing .aep in {profile.composite_subfolder} — shot is done.")
        result.skipped = True
        result.success = True
        return result

    # 2) Notion status (already attached during scan).
    n = shot.notion
    if not n.found:
        result.warnings.append("No Notion row found for this shot.")
        log("  WARN: no Notion row matched this shot code.")
    else:
        log(
            f"  Notion: BG={', '.join(n.bgs) or '(none)'} "
            f"animated={n.bg_animated} "
            f"{profile.notion.queue_status_prop}={n.queue_value or '(none)'}"
        )

    # 3) Roto (Photoshop) — one PSD per asset subfolder. Skipped if this
    # project doesn't use Photoshop sequencing.
    if not roto_enabled:
        log("  Roto stage disabled for this project — skipping Photoshop.")
    elif not shot.assets:
        result.warnings.append(f"No asset subfolders in {profile.roto_source_subfolder}.")
        log(f"  WARN: no asset subfolders under {profile.roto_source_subfolder}.")
    for asset in (shot.assets if roto_enabled else []):
        out_psd = asset.folder / profile.roto_psd_template.format(asset=asset.code)
        if not asset.has_frames:
            result.warnings.append(f"Asset {asset.code} has no frames — skipped.")
            log(f"  WARN: asset {asset.code} has no importable frames — skipping roto.")
            continue
        log(f"  {tag}{roto.describe(asset.frames, out_psd)}")
        if not dry_run:
            try:
                out = roto.run_roto(asset.frames, out_psd, profile)
                log(f"    Photoshop: {out}")
            except Exception as e:  # surfaced, not swallowed
                result.error = f"Roto failed for {asset.code}: {e}"
                log(f"  ERROR: {result.error}")
                return result
        result.psds.append(out_psd)

    # 4) AE assembly — import into the existing template bins. Skipped entirely
    # (including BG import) if this project doesn't do AE assembly.
    if not ae_assembly_enabled:
        log("  AE assembly disabled for this project — skipping After Effects.")
        result.success = True
        log(f"  {tag}DONE.")
        return result

    imports: List[ae.ImportItem] = []

    # BG(s) — always imported into the AE BG bin (skipped only if animated).
    # The bg_to_psd toggle only controls WHETHER the BG is converted to a PSD
    # first; when off, the raw BG image from its folder is imported directly.
    if n.bgs and n.bg_animated:
        log(f"  BG {', '.join(n.bgs)} flagged animated — skipping static BG import.")
    elif n.bgs:
        if bg_library_path is None:
            result.warnings.append("BG library not set — cannot import BG.")
            log("  WARN: BG library folder not set; skipping BG import.")
        else:
            for bg_name in n.bgs:
                bg_target: Optional[Path] = None
                if bg_to_psd_enabled:
                    # Convert (or reuse) a PSD in the BG's folder, import that.
                    bg_src = bg_library.resolve_bg_source(bg_library_path, bg_name, profile)
                    if bg_src is None:
                        result.warnings.append(f"Could not resolve BG '{bg_name}' in library.")
                        log(f"  WARN: no image found for BG '{bg_name}' in the library.")
                        continue
                    bg_target = bg_library.bg_psd_path(bg_src, bg_name, profile)
                    if bg_target.exists():
                        log(f"  BG PSD exists — reusing {bg_target.name}.")
                    else:
                        log(f"  {tag}{roto.describe_image_to_psd(bg_src, bg_target)}")
                        if not dry_run:
                            try:
                                out = roto.run_image_to_psd(bg_src, bg_target, profile)
                                log(f"    Photoshop: {out}")
                            except Exception as e:
                                result.error = f"BG->PSD failed for {bg_name}: {e}"
                                log(f"  ERROR: {result.error}")
                                return result
                else:
                    # No conversion — import the highest-version PSD already in
                    # the BG folder; fall back to the raw image if none exists.
                    bg_target = bg_library.resolve_bg_psd(bg_library_path, bg_name, profile)
                    if bg_target is not None:
                        log(f"  BG->PSD off — importing highest-version PSD {bg_target.name}.")
                    else:
                        bg_target = bg_library.resolve_bg_source(bg_library_path, bg_name, profile)
                        if bg_target is None:
                            result.warnings.append(f"No PSD or image for BG '{bg_name}'.")
                            log(f"  WARN: no PSD or image found for BG '{bg_name}'.")
                            continue
                        result.warnings.append(f"No PSD for BG '{bg_name}'; imported raw image.")
                        log(f"  BG->PSD off — no PSD found, importing raw BG {bg_target.name}.")
                assert bg_target is not None  # set by both branches before here
                imports.append(
                    ae.ImportItem(bg_target, profile.ae_bin_bg, label=f"BG {bg_target.name}")
                )
    else:
        result.warnings.append("No BG assigned in Notion.")
        log("  WARN: no BG assigned in Notion.")

    # Roto PSDs.
    for psd in result.psds:
        imports.append(ae.ImportItem(psd, profile.ae_bin_roto, label=f"PSD {psd.name}"))

    # Highest-version Exports file.
    exports_dir = shot.folder / profile.exports_subfolder
    if exports_dir.is_dir():
        exp = highest_version(list(exports_dir.iterdir()), profile.exports_version_regex)
        if exp is not None:
            imports.append(ae.ImportItem(exp, profile.ae_bin_ref, label=f"Export {exp.name}"))

    # Media contents.
    media_dir = shot.folder / profile.media_subfolder
    if media_dir.is_dir():
        for m in sorted(media_dir.iterdir(), key=lambda p: p.name.lower()):
            if m.is_file() and not m.name.startswith("."):
                imports.append(ae.ImportItem(m, profile.ae_bin_ref, label=f"Media {m.name}"))

    template = _template_path(project_root, ae_template_override, profile)
    comp_dir = shot.folder / profile.composite_subfolder
    out_aep = comp_dir / profile.composite_aep_template.format(code=shot.base_code)

    if not template.exists():
        result.error = f"AE template not found: {template}"
        log(f"  ERROR: {result.error}")
        return result

    log(f"  {tag}{ae.describe(out_aep, imports)}")
    if not dry_run:
        comp_dir.mkdir(parents=True, exist_ok=True)
        try:
            out = ae.run_assembly(template, out_aep, imports, profile)
            log("    After Effects:\n    " + out.replace("\n", "\n    "))
        except Exception as e:
            result.error = f"AE assembly failed: {e}"
            log(f"  ERROR: {result.error}")
            return result
        result.aep = out_aep

    result.success = True
    log(f"  {tag}DONE.")
    return result
