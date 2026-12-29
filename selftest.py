#!/usr/bin/env python3
"""Self-test for the shared core and the production manager rules.

Runs entirely in a temporary folder -- no Notion, no Adobe, no project files
touched. Run it after any change to the naming, scan, plan or rule code:

    .venv/bin/python selftest.py
"""

from __future__ import annotations

import shutil
import sys
import tempfile
from pathlib import Path

from animprod_core.dcc import version_check
from animprod_core.fsops import register_file_executors, undo_journal
from animprod_core.naming import build_name, next_version, parse_name
from animprod_core.plan import ExecutorRegistry, apply_plan
from animprod_core.profiles import DEFAULT_PROFILE as PROFILE
from animprod_core.scan import scan_project
from prod_manager.rules.organize import plan_organize
from prod_manager.rules.scaffold import plan_scaffold
from prod_manager.rules.sync import plan_sync
from prod_manager.state import build_states

FAILURES = []


def check(label: str, got, want) -> None:
    if got == want:
        print(f"  ok    {label}")
    else:
        print(f"  FAIL  {label}\n          got:  {got!r}\n          want: {want!r}")
        FAILURES.append(label)


def test_naming() -> None:
    print("naming")
    p = parse_name("LIZARDS_SH_A00005_V01.tvpp", "LIZARDS")
    check("shot code", p.shot_code, "A00005")
    check("version", p.version, 1)

    p = parse_name("LIZARDS_SH_A00020A_V02.tvpp", "LIZARDS")
    check("sub-shot letter kept", (p.shot_code, p.asset_letter), ("A00020", "A"))

    p = parse_name("SH_A00028.aep", "LIZARDS")
    check("five-digit code is not a frame", (p.shot_code, p.frame), ("A00028", None))

    p = parse_name("SH_A00005_L001.jpg", "LIZARDS")
    check("frame number", (p.shot_code, p.frame), ("A00005", 1))

    p = parse_name("LIZARDS_SH00037_NZ_V01.tvpp", "LIZARDS")
    check("legacy SH00037 form", (p.shot_code, p.numeric_code), (None, "00037"))
    check("legacy matches its shot", p.matches("A00037"), True)
    check("legacy rejects another shot", p.matches("A00038"), False)

    p = parse_name("LIZARDS_A00034_01NZ.aep", "LIZARDS")
    check("legacy version + initials", (p.version, p.initials), (1, "NZ"))

    check("build", build_name("LIZARDS", "A00005", 3, ".aep"), "LIZARDS_SH_A00005_V03.aep")
    check("next version",
          next_version(["LIZARDS_SH_A00016_V01.tvpp", "LIZARDS_SH_A00016_V02.tvpp"], "LIZARDS"),
          3)


def make_project(root: Path) -> None:
    shots = root / "01_ANIMATION" / "LIZARDS_SHOTS"
    for code in ("A00001", "A00002"):
        for folder in PROFILE.shot_folders:
            (shots / f"SH_{code}" / folder).mkdir(parents=True, exist_ok=True)
    shot1 = shots / "SH_A00001"
    (shot1 / "Misc" / "LIZARDS_SH_A00001_V01.aep").write_text("aep")
    (shot1 / "2_Rough Animation" / "LIZARDS_A00001A_V02.tvpp").write_text("tvpp")
    (shot1 / "LIZARDS_SH_A00001_V01.mp4").write_text("mp4")
    (shot1 / "4_Color Animation" / "SH_A00001_001.tif").write_text("tif")
    shot2 = shots / "SH_A00002"
    (shot2 / "Exports" / "LIZARDS_SH_A00001_V09.mp4").write_text("mp4")
    (shot2 / "2_Rough Animation" / "LIZARDS_SH00002_V01.tvpp").write_text("tvpp")
    (shot2 / ".DS_Store").write_text("noise")
    (shot2 / "1_Layout" / "LIZARDS_SH_A00002_V01_tvpp_backup").mkdir()
    shutil.rmtree(shot2 / "Renders")


def test_scan_and_rules(root: Path) -> None:
    print("scan")
    scan = scan_project(root, PROFILE)
    check("shots found", sorted(scan.shots), ["A00001", "A00002"])
    check("noise ignored", scan.shots["A00002"].folders["1_Layout"].ignored >= 1, True)
    check("missing folder detected", scan.shots["A00002"].missing_folders, ["Renders"])
    check("frame counted as paint evidence",
          len(scan.shots["A00001"].evidence(PROFILE.stage_by_key("paint"))), 1)

    print("scaffold")
    states = build_states(scan, [], PROFILE)
    plan = plan_scaffold(states, scan, PROFILE)
    check("one folder proposed", [a.summary for a in plan.actions],
          ["Create SH_A00002/Renders/"])
    check("all additive", {a.risk for a in plan.actions}, {"safe"})

    print("organise")
    plan = plan_organize(scan, PROFILE)
    summaries = sorted(a.summary for a in plan.actions)
    check("misfiled .aep", any("Misc/LIZARDS_SH_A00001_V01.aep -> 5_Composite/" in s
                               for s in summaries), True)
    check("loose file routed", any("LIZARDS_SH_A00001_V01.mp4 -> Exports/" in s
                                   for s in summaries), True)
    check("wrong shot", any("-> SH_A00001/Exports/" in s for s in summaries), True)
    check("legacy name fixed", any("LIZARDS_SH_A00002_V01.tvpp" in s for s in summaries), True)
    check("sub-shot letter preserved",
          any("-> LIZARDS_SH_A00001A_V02.tvpp" in s for s in summaries), True)
    check("frames never renamed",
          any("SH_A00001_001.tif" in a.summary for a in plan.actions), False)
    return plan


def test_apply_and_undo(root: Path, plan) -> None:
    print("apply + undo")
    registry = register_file_executors(ExecutorRegistry())
    journal_dir = root / "_journals"

    before = sorted(str(p.relative_to(root)) for p in root.rglob("*") if p.is_file())
    report = apply_plan(plan, registry, dry_run=True, journal_dir=journal_dir)
    after_dry = sorted(str(p.relative_to(root)) for p in root.rglob("*") if p.is_file())
    check("dry run changes nothing", after_dry, before)
    check("dry run applies nothing", report.applied, 0)

    expected = len(plan.selected_actions)   # applied actions stop being pending
    report = apply_plan(plan, registry, dry_run=False, journal_dir=journal_dir,
                        stamp="selftest")
    check("all actions applied", (report.applied, report.failed), (expected, 0))
    moved = sorted(str(p.relative_to(root)) for p in root.rglob("*") if p.is_file())
    check("tree actually changed", moved != before, True)

    undone = undo_journal(journal_dir / "journal-selftest.jsonl")
    restored = sorted(str(p.relative_to(root)) for p in root.rglob("*")
                      if p.is_file() and "_journals" not in str(p))
    check("undo count", undone, report.applied)
    check("undo restores the tree exactly", restored, before)


def test_sync_guardrails() -> None:
    print("sync guardrails")

    class FakeRow:
        def __init__(self, title, values):
            self.title, self.page_id, self.asset_letter = title, "page-" + title, None
            self._values = values
        def get(self, prop):
            return self._values.get(prop)

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        make_project(root)
        scan = scan_project(root, PROFILE)
        states = build_states(scan, [], PROFILE)

        # CUT is a decision, not a state -- never touched.
        states["A00001"].rows = [FakeRow("SH_A00001", {"PAINT": "CUT"})]
        plan = plan_sync(states, PROFILE)
        check("terminal value untouched",
              any(a.payload.get("prop") == "PAINT" for a in plan.actions), False)

        # Files present, tracker says Not started -> propose In progress only.
        states["A00001"].rows = [FakeRow("SH_A00001", {"PAINT": "Not started"})]
        plan = plan_sync(states, PROFILE)
        paint = [a for a in plan.actions if a.payload.get("prop") == "PAINT"]
        check("started, not done", [a.payload["value"] for a in paint], ["In progress"])

        # Tracker claims Done with nothing on disk -> reported, never downgraded.
        states["A00001"].rows = [FakeRow("SH_A00001", {"CLEAN": "Done"})]
        plan = plan_sync(states, PROFILE)
        check("no downgrade proposed",
              any(a.payload.get("prop") == "CLEAN" for a in plan.actions), False)
        check("downgrade reported instead",
              any("CLEAN" in note for note in plan.notes), True)


def test_app_resolution() -> None:
    """Adobe app names resolve to whatever version is installed, not a year."""
    print("adobe app resolution")
    from animprod_core.dcc import apps
    from animprod_core.profiles import DEFAULT_PROFILE

    original = apps.APPLICATIONS
    with tempfile.TemporaryDirectory() as tmp:
        fake = Path(tmp)
        for name in ("Adobe Photoshop 2025", "Adobe Photoshop 2027",
                     "Adobe Premiere Pro 2027"):
            (fake / f"{name}.app").mkdir()
        apps.APPLICATIONS = fake
        try:
            # Pinned year absent -> newest installed is used instead.
            check("falls back to newest installed",
                  apps.resolve_app_name("Adobe Photoshop 2026", "photoshop"),
                  "Adobe Photoshop 2027")
            # Pinned year present -> honoured exactly.
            check("honours an installed pin",
                  apps.resolve_app_name("Adobe Photoshop 2025", "photoshop"),
                  "Adobe Photoshop 2025")
            # Nothing matching installed -> preferred returned unchanged.
            check("preferred kept when none installed",
                  apps.resolve_app_name("Adobe After Effects 2026", "after effects"),
                  "Adobe After Effects 2026")
            # Premiere resolves version-agnostically too: the profile default
            # ("...2026") is not installed, so the newest Premiere is used.
            check("premiere default resolves to installed version",
                  apps.resolve_app_name(DEFAULT_PROFILE.premiere_app_name, "premiere"),
                  "Adobe Premiere Pro 2027")
        finally:
            apps.APPLICATIONS = original


def test_premiere_launch() -> None:
    """Rough-cut resolution + the open_in_app launch command."""
    print("premiere rough cut")
    from animprod_core.dcc import apps
    from lizards_automation.adobe import premiere
    from lizards_automation.project_profile import DEFAULT_PROFILE as LIZ

    with tempfile.TemporaryDirectory() as tmp:
        edit = Path(tmp) / "02_EDIT"
        edit.mkdir()
        for name in ("LIZARDS_Rough cut_V03.prproj",
                     "LIZARDS_Rough cut_V04.prproj",
                     "LIZARDS_Rough cut_V04_1.prproj",
                     "LIZARDS_Rough cut_V05.prproj",
                     "LIZARDS_CONTENT_V09.prproj",   # higher V, but not a rough cut
                     "LIZARDS_Rough cut_notes.txt"):  # wrong suffix
            (edit / name).write_text("x")

        found = premiere.find_rough_cut(edit, LIZ)
        check("picks highest-version rough cut",
              found.name if found else None, "LIZARDS_Rough cut_V05.prproj")
        check("describe names the rough cut",
              "LIZARDS_Rough cut_V05.prproj" in premiere.describe_open(found, edit),
              True)

        # A folder with no rough cut (only the CONTENT project) -> None.
        other = Path(tmp) / "empty_edit"
        other.mkdir()
        (other / "LIZARDS_CONTENT_V01.prproj").write_text("x")
        check("no rough cut found",
              premiere.find_rough_cut(other, LIZ), None)
        check("describe reports none",
              premiere.describe_open(None, other).startswith("no rough-cut"), True)

        # Missing folder -> None, never raises.
        check("missing folder yields None",
              premiere.find_rough_cut(Path(tmp) / "nope", LIZ), None)

    # open_in_app builds the right `open -a` command, with and without files.
    calls = []

    class _Done:
        returncode = 0
        stderr = ""
        stdout = ""

    original_run = apps.subprocess.run
    apps.subprocess.run = lambda cmd, **kw: calls.append(cmd) or _Done()
    try:
        apps.open_in_app("Adobe Premiere Pro 2027", Path("/a/rough.prproj"))
        check("open with a file",
              calls[-1], ["open", "-a", "Adobe Premiere Pro 2027", "/a/rough.prproj"])
        msg = apps.open_in_app("Adobe Premiere Pro 2027")
        check("launch with no files",
              calls[-1], ["open", "-a", "Adobe Premiere Pro 2027"])
        check("launch message", msg, "launched Adobe Premiere Pro 2027")
    finally:
        apps.subprocess.run = original_run


def test_version_check() -> None:
    print("adobe version check")
    baseline = {"photoshop": 2026, "after effects": 2026}

    # Simulate a newer Photoshop but an up-to-date After Effects.
    installed = {
        "photoshop": Path("/Applications/Adobe Photoshop 2027/Adobe Photoshop 2027.app"),
        "after effects": Path("/Applications/Adobe After Effects 2026/AE.app"),
    }
    original = version_check.find_app
    version_check.find_app = lambda *frags: installed.get(frags[0])
    try:
        notices = version_check.detect_newer(baseline)
        check("one app flagged", [n.app for n in notices], ["Photoshop"])
        check("installed year parsed", notices[0].installed_year, 2027)
        url = version_check.issue_url(notices)
        check("issue url is a new-issue link", "/issues/new?" in url, True)
        check("issue url names the app", "Photoshop+2027" in url, True)

        # Nothing newer than baseline -> no notices.
        version_check.find_app = lambda *frags: Path(
            "/Applications/Adobe Photoshop 2026/x.app"
        )
        check("nothing flagged when at baseline", version_check.detect_newer(baseline), [])

        # App not installed -> no notice, no error.
        version_check.find_app = lambda *frags: None
        check("missing app is ignored", version_check.detect_newer(baseline), [])
    finally:
        version_check.find_app = original


def main() -> int:
    print("Production manager self-test\n")
    test_naming()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        make_project(root)
        plan = test_scan_and_rules(root)
        test_apply_and_undo(root, plan)
    test_sync_guardrails()
    test_app_resolution()
    test_premiere_launch()
    test_version_check()

    print()
    if FAILURES:
        print(f"{len(FAILURES)} FAILURE(S): " + ", ".join(FAILURES))
        return 1
    print("all checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
