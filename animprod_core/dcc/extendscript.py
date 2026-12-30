"""Run ExtendScript (.jsx) against Photoshop / After Effects on macOS.

The ``app_name`` passed in is whatever release is installed; callers resolve
it version-agnostically via ``animprod_core.dcc.apps.resolve_app_name`` rather
than hard-coding a year.

Photoshop is driven with AppleScript ``do javascript``; After Effects with
``DoScriptFile``. Both are invoked through ``osascript``.
"""

from __future__ import annotations

import json
import subprocess
import tempfile
import time
from pathlib import Path

SCRIPT_DIR = Path(tempfile.gettempdir()) / "lizards_automation_scripts"


class AdobeScriptError(Exception):
    """Raised when an ExtendScript run fails."""


def write_script(name: str, source: str) -> Path:
    """Write a .jsx to a temp dir and return its path."""
    SCRIPT_DIR.mkdir(parents=True, exist_ok=True)
    path = SCRIPT_DIR / name
    path.write_text(source, encoding="utf-8")
    return path


def _run_osascript(applescript: str, timeout: int) -> str:
    """Run an AppleScript via ``osascript`` and return its trimmed stdout.

    Parameters
    ----------
    applescript : str
        The AppleScript source to execute.
    timeout : int
        Seconds to wait before giving up.

    Returns
    -------
    str
        The command's standard output, stripped.

    Raises
    ------
    AdobeScriptError
        If ``osascript`` is missing, times out, or exits non-zero.
    """
    try:
        proc = subprocess.run(
            ["osascript", "-e", applescript],
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except FileNotFoundError as e:  # pragma: no cover - macOS always has it
        raise AdobeScriptError("osascript not found (macOS only).") from e
    except subprocess.TimeoutExpired as e:
        raise AdobeScriptError(f"Adobe script timed out after {timeout}s.") from e
    if proc.returncode != 0:
        raise AdobeScriptError(
            (proc.stderr or proc.stdout or "Unknown osascript error").strip()
        )
    return proc.stdout.strip()


def run_photoshop(script_path: Path, app_name: str, timeout: int = 600) -> str:
    """Execute a ``.jsx`` in Photoshop via AppleScript ``do javascript``.

    Parameters
    ----------
    script_path : Path
        The ExtendScript file to run.
    app_name : str
        The Photoshop ``.app`` bundle name to drive.
    timeout : int, optional
        Seconds to wait for the script.

    Returns
    -------
    str
        Whatever the script returns, as text.
    """
    # Read the script into text OUTSIDE the tell block and pass the text to
    # do javascript. Passing a file object from /var/folders is unreliable
    # (Photoshop error -1728), so we hand it the source directly.
    applescript = (
        f'set jsxText to (read (POSIX file "{script_path}") as «class utf8»)\n'
        f'tell application "{app_name}"\n'
        f"    activate\n"
        f"    do javascript jsxText\n"
        f"end tell"
    )
    return _run_osascript(applescript, timeout)


def _ensure_ae_ready(app_name: str, wait: int = 60) -> None:
    """Launch AE and wait until its scripting connection is live.

    A cold-launching AE raises -609 ("Connection is invalid") if scripted too
    early, so we poll a trivial DoScript until it succeeds.
    """
    subprocess.run(["open", "-a", app_name], capture_output=True)
    probe = f'tell application "{app_name}" to DoScript "1"'
    deadline = time.time() + wait
    last = ""
    while time.time() < deadline:
        proc = subprocess.run(
            ["osascript", "-e", probe], capture_output=True, text=True
        )
        if proc.returncode == 0:
            return
        last = (proc.stderr or proc.stdout).strip()
        time.sleep(2)
    raise AdobeScriptError(f"After Effects did not become scriptable: {last}")


def run_after_effects(script_path: Path, app_name: str, timeout: int = 600) -> str:
    """Execute a ``.jsx`` in After Effects via ``DoScriptFile``.

    Waits for AE's scripting connection to come up first (see
    :func:`_ensure_ae_ready`).

    Parameters
    ----------
    script_path : Path
        The ExtendScript file to run.
    app_name : str
        The After Effects ``.app`` bundle name to drive.
    timeout : int, optional
        Seconds to wait for the script.

    Returns
    -------
    str
        The ``osascript`` status output (AE reports results via files).
    """
    _ensure_ae_ready(app_name)
    applescript = (
        f'tell application "{app_name}"\n'
        f"    activate\n"
        f'    DoScriptFile "{script_path}"\n'
        f"end tell"
    )
    return _run_osascript(applescript, timeout)


def run_premiere(script_path: Path, app_name: str, timeout: int = 600) -> str:
    """Execute a ``.jsx`` in Premiere Pro via AppleScript ``DoScriptFile``.

    Premiere does **not** support the Photoshop-style ``do javascript`` path,
    and its external scripting story is less standardised than After Effects':
    the viable routes are this AppleScript ``DoScriptFile`` (mirroring the AE
    bridge), a command-line ``es.processFile`` call against the Premiere binary,
    or a BridgeTalk relay through Adobe Bridge. This implementation uses
    ``DoScriptFile`` for consistency with the existing AE runner; because it
    cannot be exercised headlessly in CI, **verify it against the installed
    Premiere release** before relying on it. Should ``DoScriptFile`` prove
    unavailable on the target version, swap the AppleScript body here for the
    chosen alternative -- callers and the ExtendScript they pass are unaffected,
    since results come back through a result file, not this return value.

    Parameters
    ----------
    script_path : Path
        The ExtendScript file to run.
    app_name : str
        The Premiere Pro ``.app`` bundle name to drive.
    timeout : int, optional
        Seconds to wait for the script.

    Returns
    -------
    str
        The ``osascript`` status output (Premiere reports results via files).
    """
    subprocess.run(["open", "-a", app_name], capture_output=True)
    applescript = (
        f'tell application "{app_name}"\n'
        f"    activate\n"
        f'    DoScriptFile "{script_path}"\n'
        f"end tell"
    )
    try:
        return _run_osascript(applescript, timeout)
    except AdobeScriptError as e:
        msg = str(e)
        # -2740/-2741 are AppleScript terminology (compile) errors: the app
        # does not expose the DoScriptFile command. Recent Premiere releases
        # drop ExtendScript/AppleScript scripting entirely (see issue #62), so
        # surface that cause instead of the raw osascript error.
        if "-2740" in msg or "-2741" in msg:
            raise AdobeScriptError(
                f"{app_name} does not recognize the DoScriptFile scripting "
                f"command. This Premiere version likely lacks ExtendScript / "
                f"AppleScript scripting (see issue #62); use a version that "
                f"supports it. Original error: {msg}"
            ) from e
        raise


def js_string(value: str) -> str:
    """Safely embed a Python string as a JS string literal."""
    return json.dumps(value)


def js_array(values) -> str:
    """Safely embed a list of strings as a JS array literal."""
    return json.dumps(list(values))
