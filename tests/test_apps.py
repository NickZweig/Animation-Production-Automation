"""Unit tests for version-agnostic Adobe application resolution."""

from __future__ import annotations

from pathlib import Path

import pytest

from animprod_core.dcc import apps
from animprod_core.profiles import DEFAULT_PROFILE


@pytest.fixture
def fake_applications(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Point ``apps.APPLICATIONS`` at a tmp dir of fake ``.app`` bundles."""
    for name in (
        "Adobe Photoshop 2025",
        "Adobe Photoshop 2027",
        "Adobe Premiere Pro 2027",
    ):
        (tmp_path / f"{name}.app").mkdir()
    monkeypatch.setattr(apps, "APPLICATIONS", tmp_path)
    return tmp_path


def test_falls_back_to_newest_installed(fake_applications: Path) -> None:
    """An absent pinned year falls back to the newest installed bundle."""
    assert apps.resolve_app_name("Adobe Photoshop 2026", "photoshop") == "Adobe Photoshop 2027"


def test_honours_installed_pin(fake_applications: Path) -> None:
    """A pinned year that is installed is honoured exactly."""
    assert apps.resolve_app_name("Adobe Photoshop 2025", "photoshop") == "Adobe Photoshop 2025"


def test_preferred_kept_when_none_installed(fake_applications: Path) -> None:
    """With nothing matching installed, the preferred name is returned as-is."""
    assert (
        apps.resolve_app_name("Adobe After Effects 2026", "after effects")
        == "Adobe After Effects 2026"
    )


def test_premiere_default_resolves(fake_applications: Path) -> None:
    """The Premiere default (…2026, not installed) resolves to the newest present."""
    resolved = apps.resolve_app_name(DEFAULT_PROFILE.premiere_app_name, "premiere")
    assert resolved == "Adobe Premiere Pro 2027"


def test_open_in_app_builds_command(monkeypatch: pytest.MonkeyPatch) -> None:
    """``open_in_app`` builds the right ``open -a`` command, with and without files."""
    calls = []

    class _Done:
        """Stand-in for a successful ``subprocess.run`` result."""

        returncode = 0
        stderr = ""
        stdout = ""

    monkeypatch.setattr(apps.subprocess, "run", lambda cmd, **kw: calls.append(cmd) or _Done())

    apps.open_in_app("Adobe Premiere Pro 2027", Path("/a/rough.prproj"))
    assert calls[-1] == ["open", "-a", "Adobe Premiere Pro 2027", "/a/rough.prproj"]

    msg = apps.open_in_app("Adobe Premiere Pro 2027")
    assert calls[-1] == ["open", "-a", "Adobe Premiere Pro 2027"]
    assert msg == "launched Adobe Premiere Pro 2027"
