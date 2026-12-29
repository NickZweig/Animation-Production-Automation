"""Photoshop roto automation.

For one asset subfolder: create a working PSD, import every frame as its own
layer, run the LIZARDS_V05 action on each layer (which builds a true vector
mask), and save the PSD into that subfolder named to match the asset.
"""

from __future__ import annotations

from pathlib import Path
from typing import List

from animprod_core.dcc.apps import resolve_app_name

from ..project_profile import ProjectProfile
from . import extendscript as es

# Roto ExtendScript. Modeled on the project's proven LIZARDS_SCRIPT_V04.jsx:
# select each layer by 1-based index, then app.doAction(name, set).
_ROTO_JS = r"""#target photoshop
app.displayDialogs = DialogModes.NO;

var FRAMES = __FRAMES__;
var OUT_PATH = __OUT__;
var ACTION_SET = __SET__;
var ACTION_NAME = __ACTION__;

function baseName(p) {
    var f = new File(p);
    var n = decodeURI(f.name);
    var dot = n.lastIndexOf(".");
    return dot > 0 ? n.substring(0, dot) : n;
}

function selectLayerByIndex(index) {
    var desc = new ActionDescriptor();
    var ref = new ActionReference();
    ref.putIndex(charIDToTypeID("Lyr "), index);
    desc.putReference(charIDToTypeID("null"), ref);
    desc.putBoolean(charIDToTypeID("MkVs"), false);
    executeAction(charIDToTypeID("slct"), desc, DialogModes.NO);
}

if (FRAMES.length === 0) {
    throw new Error("No frames to import.");
}

// Base working document = first frame opened; convert its background layer
// to a normal layer so a vector mask can be applied.
var work = app.open(new File(FRAMES[0]));
app.activeDocument = work;
if (work.activeLayer.isBackgroundLayer) {
    work.activeLayer.isBackgroundLayer = false;
}
work.activeLayer.name = baseName(FRAMES[0]);

// Import remaining frames as their own layers.
for (var i = 1; i < FRAMES.length; i++) {
    var src = app.open(new File(FRAMES[i]));
    var dup = src.activeLayer.duplicate(work, ElementPlacement.PLACEATBEGINNING);
    src.close(SaveOptions.DONOTSAVECHANGES);
    app.activeDocument = work;
    dup.name = baseName(FRAMES[i]);
}

// Run the action on every layer (top to bottom, 1-based indices).
var total = work.layers.length;
for (var j = total; j >= 1; j--) {
    selectLayerByIndex(j);
    if (work.activeLayer.kind != LayerKind.NORMAL) { continue; }
    try {
        app.doAction(ACTION_NAME, ACTION_SET);
    } catch (e) {
        $.writeln("Layer " + j + " action failed: " + e);
    }
}

// Save PSD (with layers) into the asset subfolder.
var opts = new PhotoshopSaveOptions();
opts.layers = true;
opts.embedColorProfile = true;
work.saveAs(new File(OUT_PATH), opts, true, Extension.LOWERCASE);
work.close(SaveOptions.DONOTSAVECHANGES);

"OK:" + OUT_PATH;
"""


def build_roto_script(frames: List[Path], out_psd: Path, profile: ProjectProfile) -> str:
    """Build the roto ExtendScript that stacks *frames* and runs the roto action."""
    return (
        _ROTO_JS.replace("__FRAMES__", es.js_array(str(p) for p in frames))
        .replace("__OUT__", es.js_string(str(out_psd)))
        .replace("__SET__", es.js_string(profile.ps_action_set))
        .replace("__ACTION__", es.js_string(profile.ps_action_name))
    )


def describe(frames: List[Path], out_psd: Path) -> str:
    """Return a one-line preview of the roto step (for dry-run logging)."""
    return (
        f"roto: {len(frames)} frame(s) -> {out_psd.name} "
        f"(in {out_psd.parent.name}/)"
    )


def run_roto(frames: List[Path], out_psd: Path, profile: ProjectProfile) -> str:
    """Generate + run the roto script. Returns Photoshop's result string."""
    script = build_roto_script(frames, out_psd, profile)
    path = es.write_script(f"roto_{out_psd.stem}.jsx", script)
    app_name = resolve_app_name(profile.photoshop_app_name, "photoshop")
    return es.run_photoshop(path, app_name)


# Save an image as a PSD, unchanged (no action). Used for BGs.
_TO_PSD_JS = r"""#target photoshop
app.displayDialogs = DialogModes.NO;
var SRC = __SRC__;
var OUT = __OUT__;
var doc = app.open(new File(SRC));
var opts = new PhotoshopSaveOptions();
opts.layers = true;
opts.embedColorProfile = true;
doc.saveAs(new File(OUT), opts, true, Extension.LOWERCASE);
doc.close(SaveOptions.DONOTSAVECHANGES);
"OK:" + OUT;
"""


def build_image_to_psd_script(source: Path, out_psd: Path) -> str:
    """Build the ExtendScript that saves *source* as a PSD (no action applied)."""
    return _TO_PSD_JS.replace("__SRC__", es.js_string(str(source))).replace(
        "__OUT__", es.js_string(str(out_psd))
    )


def describe_image_to_psd(source: Path, out_psd: Path) -> str:
    """Return a one-line preview of the BG-to-PSD step (for dry-run logging)."""
    return f"bg->psd: {source.name} -> {out_psd.name} (in {out_psd.parent.name}/)"


def run_image_to_psd(source: Path, out_psd: Path, profile: ProjectProfile) -> str:
    """Open an image and save it as a PSD in place. Returns PS result string."""
    script = build_image_to_psd_script(source, out_psd)
    path = es.write_script(f"topsd_{out_psd.stem}.jsx", script)
    app_name = resolve_app_name(profile.photoshop_app_name, "photoshop")
    return es.run_photoshop(path, app_name)
