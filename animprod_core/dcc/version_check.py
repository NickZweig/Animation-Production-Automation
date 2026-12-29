"""Detect when a newer Adobe release is installed than the code was tested on.

Purely local: it reads the installed ``/Applications`` bundles (via
:func:`animprod_core.dcc.apps.find_app`) and compares the newest year found for
each app against a recorded "tested-against" baseline. It never polls the web
and never writes anything -- when a newer version is found it just reports it,
and offers a pre-filled GitHub *new issue* URL the user can open to file a
compatibility task. This keeps to the project's propose-then-apply principle:
notify, don't act.

Maintainers bump :data:`TESTED_BASELINE` once a new release has been verified.
"""

from __future__ import annotations

import re
import urllib.parse
from dataclasses import dataclass
from typing import Dict, List, Optional

from .apps import find_app

# The GitHub repository that compatibility issues are filed against.
REPO_URL = "https://github.com/NickZweig/Animation-Production-Automation"

# The newest Adobe release (by year) the code has been tested against, per app.
# Keyed by the lower-cased name fragment passed to ``find_app``. Bump an entry
# after verifying the pipeline against that year.
TESTED_BASELINE: Dict[str, int] = {
    "photoshop": 2026,
    "after effects": 2026,
    "premiere": 2026,
}

_YEAR_RE = re.compile(r"(20\d{2})")


def _installed_year(*fragments: str) -> Optional[int]:
    """Return the year in the newest installed bundle name, or ``None``.

    Parameters
    ----------
    *fragments : str
        Name fragments identifying the app family (as for ``find_app``).

    Returns
    -------
    int or None
        The four-digit year parsed from the bundle stem, or ``None`` when the
        app is not installed or carries no year in its name.
    """
    bundle = find_app(*fragments)
    if bundle is None:
        return None
    years = _YEAR_RE.findall(bundle.stem)
    return int(years[-1]) if years else None


@dataclass
class VersionNotice:
    """A newer-than-tested Adobe install worth flagging."""

    app: str
    installed_year: int
    baseline_year: int

    def describe(self) -> str:
        """One-line human-readable summary of the notice."""
        return (
            f"{self.app}: {self.installed_year} installed, but the code was "
            f"tested against {self.baseline_year} -- verify compatibility."
        )


def detect_newer(baseline: Optional[Dict[str, int]] = None) -> List[VersionNotice]:
    """Find installed Adobe apps newer than their tested baseline.

    Parameters
    ----------
    baseline : dict of str to int, optional
        Fragment -> tested year. Defaults to :data:`TESTED_BASELINE`.

    Returns
    -------
    list of VersionNotice
        One notice per app whose newest installed year exceeds its baseline;
        empty when everything installed is at or below the baseline.
    """
    baseline = TESTED_BASELINE if baseline is None else baseline
    notices: List[VersionNotice] = []
    for fragment, tested in baseline.items():
        installed = _installed_year(fragment)
        if installed is not None and installed > tested:
            notices.append(
                VersionNotice(
                    app=fragment.title(),
                    installed_year=installed,
                    baseline_year=tested,
                )
            )
    return notices


def issue_url(notices: List[VersionNotice], repo_url: str = REPO_URL) -> str:
    """Build a pre-filled GitHub *new issue* URL for the given notices.

    The user opens the URL and reviews/submits the issue themselves -- nothing
    is posted automatically and no token is needed.

    Parameters
    ----------
    notices : list of VersionNotice
        The newer-than-tested apps to mention.
    repo_url : str, optional
        Base repository URL. Defaults to :data:`REPO_URL`.

    Returns
    -------
    str
        A ``.../issues/new?...`` URL with title, body, and label pre-filled.
    """
    apps_list = ", ".join(f"{n.app} {n.installed_year}" for n in notices)
    title = f"Adobe compatibility: verify {apps_list}"
    body_lines = [
        "A newer Adobe release is installed than the code was tested against:",
        "",
    ]
    body_lines += [
        f"- {n.app}: installed {n.installed_year}, tested baseline {n.baseline_year}"
        for n in notices
    ]
    body_lines += [
        "",
        "Verify the pipeline still works and bump `TESTED_BASELINE` in "
        "`animprod_core/dcc/version_check.py` once confirmed.",
    ]
    query = urllib.parse.urlencode(
        {"title": title, "body": "\n".join(body_lines), "labels": "Todo"}
    )
    return f"{repo_url}/issues/new?{query}"
