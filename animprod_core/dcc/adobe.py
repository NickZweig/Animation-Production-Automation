"""Adobe bridges built on the ExtendScript runner.

Only the operations this app needs: probe an app's version, and create a new
project/document from a template. The heavier Photoshop roto and After Effects
assembly work already lives in the first app.
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

from .extendscript import (
    AdobeScriptError,
    js_string,
    run_after_effects,
    run_photoshop,
    write_script,
)


def probe_photoshop(app_name: str) -> str:
    """Return the installed Photoshop version by running a one-line script.

    Parameters
    ----------
    app_name : str
        The Photoshop ``.app`` bundle name to drive.

    Returns
    -------
    str
        The reported ``app.version`` string.
    """
    script = write_script("probe_ps.jsx", "app.version;")
    return run_photoshop(script, app_name, timeout=120)


def probe_after_effects(app_name: str) -> str:
    """AE's DoScriptFile returns a status code, so the script reports via a file."""
    report = Path(tempfile.gettempdir()) / "animprod_ae_probe.json"
    source = f"""
    (function () {{
        var out = new File({js_string(str(report))});
        out.open('w');
        out.write('{{"version": "' + app.version + '"}}');
        out.close();
        return 1;
    }})();
    """
    script = write_script("probe_ae.jsx", source)
    run_after_effects(script, app_name, timeout=180)
    if not report.exists():
        raise AdobeScriptError("After Effects ran but wrote no report file.")
    return json.loads(report.read_text(encoding="utf-8")).get("version", "unknown")


def new_ae_project_from_template(template: Path, dest: Path, app_name: str) -> str:
    """Open a template .aep and save it as ``dest`` (never overwriting).

    ``close(DO_NOT_SAVE_CHANGES)`` first, or a modified open project pops a
    save dialog and the script hangs waiting on it.
    """
    if not template.is_file():
        raise AdobeScriptError(f"No AE template at {template}")
    if dest.exists():
        raise AdobeScriptError(f"Already exists: {dest}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    report = Path(tempfile.gettempdir()) / "animprod_ae_newproject.json"
    source = f"""
    (function () {{
        var result = {{"ok": false, "error": ""}};
        try {{
            if (app.project) {{ app.project.close(CloseOptions.DO_NOT_SAVE_CHANGES); }}
            app.open(new File({js_string(str(template))}));
            app.project.save(new File({js_string(str(dest))}));
            result.ok = true;
        }} catch (e) {{ result.error = e.toString(); }}
        var out = new File({js_string(str(report))});
        out.open('w'); out.write('{{"ok": ' + result.ok + ', "error": "' +
            result.error.replace(/"/g, "'") + '"}}'); out.close();
        return 1;
    }})();
    """
    script = write_script("ae_new_project.jsx", source)
    run_after_effects(script, app_name, timeout=600)
    if not report.exists():
        raise AdobeScriptError("After Effects ran but wrote no report file.")
    data = json.loads(report.read_text(encoding="utf-8"))
    if not data.get("ok"):
        raise AdobeScriptError(data.get("error") or "Unknown After Effects error.")
    return f"created {dest.name}"
