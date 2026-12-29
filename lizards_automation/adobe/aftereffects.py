"""After Effects assembly automation.

Opens the existing template .aep (bins already built — the app never creates
comps), imports files into the correct bins, and saves the project into the
shot's 5_Composite folder.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import List

from animprod_core.dcc.apps import resolve_app_name

from ..project_profile import ProjectProfile
from . import extendscript as es


@dataclass
class ImportItem:
    """One file to import into the AE template, and where it goes."""

    path: Path
    bin: str          # slash-separated bin path inside the template
    as_comp: bool = False
    label: str = ""   # human-readable, for logging


_AE_JS = r"""#target aftereffects
var TEMPLATE = __TEMPLATE__;
var OUT = __OUT__;
var RESULT_FILE = __RESULT__;
var IMPORTS = __IMPORTS__;

function findFolder(path) {
    var parts = path.split("/");
    var current = null;
    for (var p = 0; p < parts.length; p++) {
        var name = parts[p];
        // rootFolder.items = true top-level; folder.items = direct children.
        var collection = (current === null) ? app.project.rootFolder.items : current.items;
        var found = null;
        for (var i = 1; i <= collection.length; i++) {
            var it = collection[i];
            if (it instanceof FolderItem && it.name === name) { found = it; break; }
        }
        if (found === null) { return null; }
        current = found;
    }
    return current;
}

function importOne(path, asComp) {
    var f = new File(path);
    if (!f.exists) { return null; }
    var io = new ImportOptions(f);
    if (asComp && io.canImportAs(ImportAsType.COMP)) {
        io.importAs = ImportAsType.COMP;
    }
    return app.project.importFile(io);
}

// Close any open project without prompting, then open the template fresh.
if (app.project) { app.project.close(CloseOptions.DO_NOT_SAVE_CHANGES); }
app.open(new File(TEMPLATE));
var report = [];

for (var k = 0; k < IMPORTS.length; k++) {
    var imp = IMPORTS[k];
    try {
        var item = importOne(imp.path, imp.asComp);
        if (item === null) { report.push("MISSING:" + imp.path); continue; }
        var folder = findFolder(imp.bin);
        if (folder !== null) {
            item.parentFolder = folder;
            report.push("OK:" + imp.bin + ":" + item.name);
        } else {
            report.push("NOBIN:" + imp.bin + ":" + item.name);
        }
    } catch (e) {
        report.push("ERR:" + imp.path + ":" + e.toString());
    }
}

var outFile = new File(OUT);
app.project.save(outFile);

report.push("SAVED:" + OUT);
var rf = new File(RESULT_FILE);
rf.encoding = "UTF-8";
rf.open("w");
rf.write(report.join("\n"));
rf.close();
"""


def build_ae_script(
    template: Path,
    out_aep: Path,
    imports: List[ImportItem],
    profile: ProjectProfile,
    result_file: Path,
) -> str:
    """Build the ExtendScript that assembles *imports* into a copy of the template.

    Parameters
    ----------
    template : Path
        The template ``.aep`` to open.
    out_aep : Path
        Where the assembled project is saved.
    imports : list of ImportItem
        Files to import and the bins they belong in.
    profile : ProjectProfile
        The active project profile.
    result_file : Path
        File the script writes its outcome to (AE returns only a status code).

    Returns
    -------
    str
        The ready-to-run ``.jsx`` source.
    """
    payload = [
        {"path": str(i.path), "bin": i.bin, "asComp": bool(i.as_comp)}
        for i in imports
    ]
    return (
        _AE_JS.replace("__TEMPLATE__", es.js_string(str(template)))
        .replace("__OUT__", es.js_string(str(out_aep)))
        .replace("__RESULT__", es.js_string(str(result_file)))
        .replace("__IMPORTS__", json.dumps(payload))
    )


def describe(out_aep: Path, imports: List[ImportItem]) -> str:
    """Return a human-readable preview of the assembly (for dry-run logging)."""
    lines = [f"AE assembly -> {out_aep}"]
    for i in imports:
        lines.append(f"    import [{i.bin}] {i.label or i.path.name}")
    return "\n".join(lines)


def run_assembly(
    template: Path, out_aep: Path, imports: List[ImportItem], profile: ProjectProfile
) -> str:
    """Build and run the assembly script in After Effects; return its result."""
    result_file = es.SCRIPT_DIR / f"assemble_{out_aep.stem}.result.txt"
    if result_file.exists():
        result_file.unlink()
    script = build_ae_script(template, out_aep, imports, profile, result_file)
    path = es.write_script(f"assemble_{out_aep.stem}.jsx", script)
    app_name = resolve_app_name(profile.aftereffects_app_name, "after effects")
    es.run_after_effects(path, app_name)
    if result_file.exists():
        return result_file.read_text(encoding="utf-8")
    return "(no result file written — check After Effects)"
