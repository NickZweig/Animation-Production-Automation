"""Unit tests for the newer-than-tested Adobe install detector."""

from __future__ import annotations

from pathlib import Path

import pytest

from animprod_core.dcc import version_check

BASELINE = {"photoshop": 2026, "after effects": 2026}


def test_flags_only_newer_app(monkeypatch: pytest.MonkeyPatch) -> None:
    """A newer Photoshop is flagged; an at-baseline After Effects is not."""
    installed = {
        "photoshop": Path("/Applications/Adobe Photoshop 2027/Adobe Photoshop 2027.app"),
        "after effects": Path("/Applications/Adobe After Effects 2026/AE.app"),
    }
    monkeypatch.setattr(version_check, "find_app", lambda *frags: installed.get(frags[0]))

    notices = version_check.detect_newer(BASELINE)
    assert [n.app for n in notices] == ["Photoshop"]
    assert notices[0].installed_year == 2027


def test_issue_url_is_prefilled(monkeypatch: pytest.MonkeyPatch) -> None:
    """The issue URL is a new-issue link naming the flagged app/version."""
    monkeypatch.setattr(
        version_check,
        "find_app",
        lambda *frags: Path("/Applications/Adobe Photoshop 2027/Adobe Photoshop 2027.app")
        if frags[0] == "photoshop"
        else None,
    )
    notices = version_check.detect_newer(BASELINE)
    url = version_check.issue_url(notices)
    assert "/issues/new?" in url
    assert "Photoshop+2027" in url


def test_nothing_flagged_at_baseline(monkeypatch: pytest.MonkeyPatch) -> None:
    """Installs at or below the baseline produce no notices."""
    monkeypatch.setattr(
        version_check,
        "find_app",
        lambda *frags: Path("/Applications/Adobe Photoshop 2026/Adobe Photoshop 2026.app"),
    )
    assert version_check.detect_newer(BASELINE) == []


def test_missing_app_ignored(monkeypatch: pytest.MonkeyPatch) -> None:
    """An app that is not installed yields no notice and no error."""
    monkeypatch.setattr(version_check, "find_app", lambda *frags: None)
    assert version_check.detect_newer(BASELINE) == []
