"""Import a rendered edit MP4 into the Premiere rough-cut project (issue #11).

This is step 3 of the edit-export process: once After Effects has rendered a
shot's MP4 (see :mod:`lizards_automation.adobe.edit_export`), bring that clip
into the project's rough-cut Premiere project, inside a dedicated footage bin.

Premiere is driven with ExtendScript through
:func:`animprod_core.dcc.extendscript.run_premiere`; like the After Effects
bridge, the script reports its outcome via a result file because the scripting
call itself returns only a status string.

The import is **idempotent**: if a clip with the same media path is already in
the footage bin, it is left alone rather than imported a second time.

Placement of the clip onto a sequence/timeline is a *separate* step and is not
implemented here (see ``docs/design/premiere-edit-import.md``).
"""

from __future__ import annotations

from pathlib import Path

from animprod_core.dcc.apps import resolve_app_name

from ..project_profile import ProjectProfile
from . import extendscript as es

_IMPORT_JS = r"""
var PRPROJ = __PRPROJ__;
var BIN_NAME = __BIN__;
var MP4 = __MP4__;
var RESULT_FILE = __RESULT__;

var report = [];

// Open the rough-cut project unless it is already the active project.
function normalize(p) { return String(p).replace(/\\/g, "/"); }
try {
    var want = normalize(PRPROJ);
    var cur = (app.project && app.project.path) ? normalize(app.project.path) : "";
    if (cur !== want) {
        app.openDocument(PRPROJ);
        report.push("OPENED:" + PRPROJ);
    } else {
        report.push("ALREADY_OPEN:" + PRPROJ);
    }
} catch (e) {
    report.push("OPENERR:" + e.toString());
}

// Find a top-level bin by name, creating it if absent.
function findOrCreateBin(name) {
    var root = app.project.rootItem;
    for (var i = 0; i < root.children.numItems; i++) {
        var it = root.children[i];
        // TYPE 2 == bin in Premiere's ProjectItemType.
        if (it.name === name && it.type === 2) { return it; }
    }
    return root.createBin(name);
}

// Is a clip with this media path already somewhere in the bin?
function alreadyImported(bin, mediaPath) {
    var want = normalize(mediaPath);
    for (var i = 0; i < bin.children.numItems; i++) {
        var it = bin.children[i];
        var mp = "";
        try { mp = it.getMediaPath(); } catch (e) { mp = ""; }
        if (mp && normalize(mp) === want) { return true; }
    }
    return false;
}

if (app.project) {
    try {
        var bin = findOrCreateBin(BIN_NAME);
        report.push("BIN:" + bin.name);
        if (alreadyImported(bin, MP4)) {
            report.push("SKIP_EXISTS:" + MP4);
        } else {
            var ok = app.project.importFiles([MP4], true, bin, false);
            report.push((ok ? "IMPORTED:" : "IMPORTERR:") + MP4);
        }
    } catch (e2) {
        report.push("ERR:" + e2.toString());
    }
} else {
    report.push("NOPROJECT");
}

var rf = new File(RESULT_FILE);
rf.encoding = "UTF-8";
rf.open("w");
rf.write(report.join("\n"));
rf.close();
"""


def build_import_script(
    prproj: Path,
    footage_bin: str,
    mp4: Path,
    result_file: Path,
) -> str:
    """Build the ExtendScript that imports ``mp4`` into the footage bin.

    Parameters
    ----------
    prproj : Path
        The rough-cut Premiere project to import into (opened if not already).
    footage_bin : str
        Name of the top-level bin to import into; created if it does not exist.
    mp4 : Path
        The rendered edit MP4 to import.
    result_file : Path
        File the script writes its outcome to (Premiere returns only a status).

    Returns
    -------
    str
        The ready-to-run ``.jsx`` source.
    """
    return (
        _IMPORT_JS.replace("__PRPROJ__", es.js_string(str(prproj)))
        .replace("__BIN__", es.js_string(footage_bin))
        .replace("__MP4__", es.js_string(str(mp4)))
        .replace("__RESULT__", es.js_string(str(result_file)))
    )


def describe_import(prproj: Path, footage_bin: str, mp4: Path) -> str:
    """Return a human-readable preview of the import (for dry-run logging)."""
    return (
        f"Premiere import: {mp4.name} -> bin '{footage_bin}' in {prproj.name}"
    )


def import_mp4_to_premiere(
    prproj: Path,
    footage_bin: str,
    mp4: Path,
    profile: ProjectProfile,
) -> str:
    """Build and run the import script in Premiere; return its result.

    Parameters
    ----------
    prproj : Path
        The rough-cut Premiere project to import into.
    footage_bin : str
        Name of the top-level bin to import into (created if missing).
    mp4 : Path
        The rendered edit MP4 to import.
    profile : ProjectProfile
        The active project profile (supplies the Premiere app name).

    Returns
    -------
    str
        The contents of the result file Premiere wrote, or a fallback message.
    """
    result_file = es.SCRIPT_DIR / f"primport_{mp4.stem}.result.txt"
    if result_file.exists():
        result_file.unlink()
    script = build_import_script(prproj, footage_bin, mp4, result_file)
    path = es.write_script(f"primport_{mp4.stem}.jsx", script)
    app_name = resolve_app_name(profile.premiere_app_name, "premiere")
    es.run_premiere(path, app_name)
    if result_file.exists():
        return result_file.read_text(encoding="utf-8")
    return "(no result file written — check Premiere Pro)"
