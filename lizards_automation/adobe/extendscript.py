"""ExtendScript runner -- now a thin re-export of the shared implementation.

The identical runner lived in both apps; it is maintained once in
``animprod_core.dcc.extendscript`` and re-exported here so this app's imports
(and its behaviour) are unchanged.
"""

from __future__ import annotations

from animprod_core.dcc.extendscript import (  # noqa: F401
    SCRIPT_DIR,
    AdobeScriptError,
    js_array,
    js_string,
    run_after_effects,
    run_photoshop,
    run_premiere,
    write_script,
)

__all__ = [
    "SCRIPT_DIR",
    "AdobeScriptError",
    "js_array",
    "js_string",
    "run_after_effects",
    "run_photoshop",
    "run_premiere",
    "write_script",
]
