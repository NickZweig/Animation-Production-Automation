"""After Effects render-to-MP4 for the edit-export process (issue #11).

Opens a shot's composited ``.aep``, finds the main comp inside the project's
configured folder (``ProjectProfile.ae_main_comp_folder``), adds it to the
render queue with an H.264 output module, and renders an MP4 for the edit.

After Effects is driven to render directly (its own render queue outputs the
MP4 in this project's setup), so no Adobe Media Encoder hand-off is scripted
here. Like the assembly bridge, AE reports results via a file because the
scripting call returns only a status code.
"""

from __future__ import annotations

from pathlib import Path

from animprod_core.dcc.apps import resolve_app_name

from ..project_profile import ProjectProfile
from . import extendscript as es

_RENDER_JS = r"""#target aftereffects
var AEP = __AEP__;
var COMP_FOLDER = __FOLDER__;
var SHOT_CODE = __CODE__;
var OUT = __OUT__;
var OM_TEMPLATE = __OM__;
var RESULT_FILE = __RESULT__;

// Find a top-level project folder by name.
function findFolder(name) {
    var items = app.project.rootFolder.items;
    for (var i = 1; i <= items.length; i++) {
        var it = items[i];
        if (it instanceof FolderItem && it.name === name) { return it; }
    }
    return null;
}

// Pick the comp in the folder whose name contains the shot code, else the
// first comp in the folder.
function pickComp(folder, code) {
    if (folder === null) { return null; }
    var first = null;
    for (var i = 1; i <= folder.items.length; i++) {
        var it = folder.items[i];
        if (it instanceof CompItem) {
            if (first === null) { first = it; }
            if (code !== "" && it.name.indexOf(code) !== -1) { return it; }
        }
    }
    return first;
}

if (app.project) { app.project.close(CloseOptions.DO_NOT_SAVE_CHANGES); }
app.open(new File(AEP));
var report = [];

var folder = findFolder(COMP_FOLDER);
if (folder === null) { report.push("NOFOLDER:" + COMP_FOLDER); }
var comp = pickComp(folder, SHOT_CODE);
if (comp === null) {
    report.push("NOCOMP:" + COMP_FOLDER);
} else {
    report.push("COMP:" + comp.name);
    var rqItem = app.project.renderQueue.items.add(comp);
    var om = rqItem.outputModule(1);
    if (OM_TEMPLATE !== "") {
        try { om.applyTemplate(OM_TEMPLATE); }
        catch (e) { report.push("OMWARN:" + e.toString()); }
    }
    om.file = new File(OUT);
    rqItem.render = true;
    try {
        app.project.renderQueue.render();
        report.push("RENDERED:" + OUT);
    } catch (e2) {
        report.push("RENDERERR:" + e2.toString());
    }
}

var rf = new File(RESULT_FILE);
rf.encoding = "UTF-8";
rf.open("w");
rf.write(report.join("\n"));
rf.close();
"""


def build_render_script(
    aep: Path,
    comp_folder: str,
    shot_code: str,
    out_mp4: Path,
    output_module: str,
    result_file: Path,
) -> str:
    """Build the ExtendScript that renders the shot's main comp to an MP4.

    Parameters
    ----------
    aep : Path
        The composited ``.aep`` to open.
    comp_folder : str
        Name of the top-level project folder holding the main comp.
    shot_code : str
        Shot code, used to disambiguate when the folder has several comps.
    out_mp4 : Path
        Destination MP4 the render writes.
    output_module : str
        Output-module template to apply; ``""`` leaves the comp's default.
    result_file : Path
        File the script writes its outcome to (AE returns only a status code).

    Returns
    -------
    str
        The ready-to-run ``.jsx`` source.
    """
    return (
        _RENDER_JS.replace("__AEP__", es.js_string(str(aep)))
        .replace("__FOLDER__", es.js_string(comp_folder))
        .replace("__CODE__", es.js_string(shot_code))
        .replace("__OUT__", es.js_string(str(out_mp4)))
        .replace("__OM__", es.js_string(output_module))
        .replace("__RESULT__", es.js_string(str(result_file)))
    )


def describe(aep: Path, comp_folder: str, out_mp4: Path) -> str:
    """Return a human-readable preview of the render (for dry-run logging)."""
    return (
        f"AE render: {aep.name} [folder '{comp_folder}'] -> {out_mp4.name}"
    )


def render_comp_to_mp4(
    aep: Path,
    comp_folder: str,
    shot_code: str,
    out_mp4: Path,
    profile: ProjectProfile,
    output_module: str,
) -> str:
    """Build and run the render script in After Effects; return its result.

    Parameters
    ----------
    aep : Path
        The composited ``.aep`` to open.
    comp_folder : str
        Name of the top-level project folder holding the main comp.
    shot_code : str
        Shot code, used to disambiguate when the folder has several comps.
    out_mp4 : Path
        Destination file the render writes (``.mp4`` or ``.mov`` per codec).
    profile : ProjectProfile
        The active project profile (supplies the After Effects app name).
    output_module : str
        Output-module template to apply for the chosen codec; ``""`` leaves the
        comp's existing output module untouched.

    Returns
    -------
    str
        The contents of the result file AE wrote, or a fallback message.
    """
    result_file = es.SCRIPT_DIR / f"render_{out_mp4.stem}.result.txt"
    if result_file.exists():
        result_file.unlink()
    script = build_render_script(
        aep, comp_folder, shot_code, out_mp4,
        output_module, result_file,
    )
    path = es.write_script(f"render_{out_mp4.stem}.jsx", script)
    app_name = resolve_app_name(profile.aftereffects_app_name, "after effects")
    es.run_after_effects(path, app_name)
    if result_file.exists():
        return result_file.read_text(encoding="utf-8")
    return "(no result file written — check After Effects)"
