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
from typing import List, Optional, Tuple

from animprod_core.dcc.apps import find_app

from ..project_profile import DEFAULT_PROFILE, ProjectProfile
from . import extendscript as es


def _resolve_premiere_app(profile: ProjectProfile) -> str:
    """Resolve the Premiere Pro bundle to drive, requiring the pinned version.

    Unlike the version-agnostic fallback used for other DCCs, Premiere's
    scripting support is version-specific -- recent releases drop the
    ExtendScript ``DoScriptFile`` bridge entirely (see issue #62). Silently
    falling back to a newer installed Premiere that lacks scripting produces a
    cryptic AppleScript terminology error deep inside a run, so this resolver
    instead requires the configured version to actually be installed and
    reports a clear, actionable error when it is not.

    Parameters
    ----------
    profile : ProjectProfile
        Supplies the pinned Premiere bundle name (``premiere_app_name``).

    Returns
    -------
    str
        The installed Premiere ``.app`` bundle stem to drive.

    Raises
    ------
    animprod_core.dcc.extendscript.AdobeScriptError
        If the pinned Premiere bundle is not installed on this machine.
    """
    preferred = profile.premiere_app_name
    bundle = find_app(preferred) if preferred else None
    if bundle is not None:
        return bundle.stem
    raise es.AdobeScriptError(
        f"Premiere Pro bundle '{preferred}' is not installed. Premiere's "
        f"scripting bridge (DoScriptFile) is version-specific and recent "
        f"releases drop it, so the pinned version must be installed rather "
        f"than silently substituting another release (see issue #62). Install "
        f"it, or set profile.premiere_app_name to an installed version that "
        f"supports ExtendScript."
    )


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
    app_name = _resolve_premiere_app(profile)
    es.run_premiere(path, app_name)
    if result_file.exists():
        return result_file.read_text(encoding="utf-8")
    return "(no result file written — check Premiere Pro)"


# Placement step (#11, step 4). Duplicates the top/reference sequence into a
# new versioned sequence and overwrites each shot's clip onto a video track at
# the sequence marker whose NAME equals the shot code.
#
# NOTE: duplicating a sequence has no single stable scripting call across
# Premiere versions, so ``duplicateTop`` probes ``clone()`` and falls back to a
# QE-DOM path, reporting which (if any) worked. The overwrite itself
# (``Track.overwriteClip``) and marker lookup are documented API. Like the
# import bridge, this needs verifying against the installed Premiere.
_PLACE_JS = r"""
var PRPROJ = __PRPROJ__;
var BIN_NAME = __BIN__;
var SEQ_SUFFIX = __SUFFIX__;
var TRACK_INDEX = __TRACK__;
var PLACEMENTS = __PLACEMENTS__;  // [[shotCode, mediaPath], ...]
var RESULT_FILE = __RESULT__;

var report = [];
function normalize(p) { return String(p).replace(/\\/g, "/"); }

// Open the rough-cut project unless it is already active.
try {
    var want = normalize(PRPROJ);
    var cur = (app.project && app.project.path) ? normalize(app.project.path) : "";
    if (cur !== want) { app.openDocument(PRPROJ); report.push("OPENED:" + PRPROJ); }
    else { report.push("ALREADY_OPEN:" + PRPROJ); }
} catch (e) { report.push("OPENERR:" + e.toString()); }

// Find a top-level bin by name.
function findBin(name) {
    var root = app.project.rootItem;
    for (var i = 0; i < root.children.numItems; i++) {
        var it = root.children[i];
        if (it.name === name && it.type === 2) { return it; }
    }
    return null;
}

// Find a clip in the bin by media path.
function findClip(bin, mediaPath) {
    var want = normalize(mediaPath);
    for (var i = 0; i < bin.children.numItems; i++) {
        var it = bin.children[i];
        var mp = "";
        try { mp = it.getMediaPath(); } catch (e) { mp = ""; }
        if (mp && normalize(mp) === want) { return it; }
    }
    return null;
}

// Next free "<base> v##" sequence name, scanning existing sequence names.
function nextSeqName(base) {
    var max = 0;
    var seqs = app.project.sequences;
    var esc = base.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    var re = new RegExp("^" + esc + " v(\\d+)$");
    for (var i = 0; i < seqs.numSequences; i++) {
        var m = seqs[i].name.match(re);
        if (m && parseInt(m[1], 10) > max) { max = parseInt(m[1], 10); }
    }
    var n = max + 1;
    return base + " v" + (n < 10 ? "0" + n : "" + n);
}

// Duplicate a sequence (best effort); return the new Sequence or null.
function duplicateTop(seq, newName) {
    try {
        if (typeof seq.clone === "function") {
            seq.clone();
            var dup = app.project.activeSequence;  // clone makes the copy active
            try { dup.name = newName; } catch (e0) {}
            return dup;
        }
    } catch (e1) { report.push("CLONEWARN:" + e1.toString()); }
    try {
        app.enableQE();
        var qeSeq = qe.project.getActiveSequence();
        if (qeSeq && typeof qeSeq.duplicate === "function") {
            qeSeq.duplicate();
            var dup2 = app.project.activeSequence;
            try { dup2.name = newName; } catch (e2) {}
            return dup2;
        }
    } catch (e3) { report.push("QEWARN:" + e3.toString()); }
    return null;
}

// Find a marker on the sequence whose name equals the shot code.
function findMarker(seq, code) {
    var markers = seq.markers;
    var m = markers.getFirstMarker();
    while (m) {
        if (m.name === code) { return m; }
        m = markers.getNextMarker(m);
    }
    return null;
}

if (app.project) {
    var bin = findBin(BIN_NAME);
    if (bin === null) {
        report.push("NOBIN:" + BIN_NAME);
    } else if (app.project.sequences.numSequences === 0) {
        report.push("NOSEQ");
    } else {
        var ref = app.project.sequences[0];
        report.push("REF:" + ref.name);
        var newName = nextSeqName(ref.name + " " + SEQ_SUFFIX);
        var dup = duplicateTop(ref, newName);
        if (dup === null) {
            report.push("DUPFAIL:could not duplicate the reference sequence");
        } else {
            report.push("NEWSEQ:" + dup.name);
            var track = dup.videoTracks[TRACK_INDEX];
            if (!track) {
                report.push("NOTRACK:" + TRACK_INDEX);
            } else {
                for (var p = 0; p < PLACEMENTS.length; p++) {
                    var code = PLACEMENTS[p][0];
                    var clip = findClip(bin, PLACEMENTS[p][1]);
                    if (clip === null) { report.push("NOCLIP:" + code); continue; }
                    var marker = findMarker(dup, code);
                    if (marker === null) { report.push("NOMARKER:" + code); continue; }
                    try {
                        track.overwriteClip(clip, marker.start.seconds);
                        report.push("PLACED:" + code + "@" + marker.start.seconds);
                    } catch (ep) {
                        report.push("PLACEERR:" + code + ":" + ep.toString());
                    }
                }
            }
        }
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


def build_place_script(
    prproj: Path,
    footage_bin: str,
    sequence_suffix: str,
    track_index: int,
    placements: List[Tuple[str, Path]],
    result_file: Path,
) -> str:
    """Build the ExtendScript that duplicates the top sequence and places clips.

    Parameters
    ----------
    prproj : Path
        The rough-cut Premiere project (opened if not already active).
    footage_bin : str
        Bin holding the already-imported clips (see :func:`build_import_script`).
    sequence_suffix : str
        Suffix for the duplicated sequence's name (``"<reference> <suffix> v##"``).
    track_index : int
        Zero-based video track to overwrite onto (``0`` == V1).
    placements : list of (str, Path)
        ``(shot_code, media_path)`` pairs; each clip is overwritten at the
        sequence marker whose name equals ``shot_code``.
    result_file : Path
        File the script writes its outcome to.

    Returns
    -------
    str
        The ready-to-run ``.jsx`` source.
    """
    pairs = [[code, str(path)] for code, path in placements]
    return (
        _PLACE_JS.replace("__PRPROJ__", es.js_string(str(prproj)))
        .replace("__BIN__", es.js_string(footage_bin))
        .replace("__SUFFIX__", es.js_string(sequence_suffix))
        .replace("__TRACK__", str(int(track_index)))
        .replace("__PLACEMENTS__", es.js_array(pairs))
        .replace("__RESULT__", es.js_string(str(result_file)))
    )


def describe_place(
    prproj: Path, sequence_suffix: str, track_index: int, placements: List[Tuple[str, Path]]
) -> str:
    """Return a human-readable preview of the placement (for dry-run logging)."""
    codes = ", ".join(code for code, _ in placements) or "(none)"
    return (
        f"Premiere placement: duplicate top sequence (+'{sequence_suffix}'), "
        f"overwrite {len(placements)} clip(s) on V{track_index + 1} at markers "
        f"[{codes}] in {prproj.name}"
    )


def place_shots_in_sequence(
    prproj: Path,
    placements: List[Tuple[str, Path]],
    profile: ProjectProfile,
) -> str:
    """Build and run the placement script in Premiere; return its result.

    Parameters
    ----------
    prproj : Path
        The rough-cut Premiere project to place into.
    placements : list of (str, Path)
        ``(shot_code, media_path)`` pairs to overwrite at their markers.
    profile : ProjectProfile
        The active project profile (supplies bin, track, suffix, app name).

    Returns
    -------
    str
        The contents of the result file Premiere wrote, or a fallback message.
    """
    result_file = es.SCRIPT_DIR / "prplace.result.txt"
    if result_file.exists():
        result_file.unlink()
    script = build_place_script(
        prproj,
        profile.premiere_footage_bin,
        profile.premiere_edit_sequence_suffix,
        profile.premiere_edit_track_index,
        placements,
        result_file,
    )
    path = es.write_script("prplace.jsx", script)
    app_name = _resolve_premiere_app(profile)
    es.run_premiere(path, app_name)
    if result_file.exists():
        return result_file.read_text(encoding="utf-8")
    return "(no result file written — check Premiere Pro)"


# Host smoke test (#11 verification). Confirms the ExtendScript Premiere host
# actually runs a script (the result-file handshake), reports the version, and
# -- when a project is supplied -- probes the fragile sequence-duplication call
# (``clone()`` then the QE-DOM fallback). It never saves the project: with a
# project it leaves an unsaved duplicate sequence to be discarded on close.
_PROBE_JS = r"""
var PRPROJ = __PRPROJ__;      // "" when not probing a project
var DO_PROJECT = __DOPROJ__;  // "1" or "0"
var RESULT_FILE = __RESULT__;

var report = [];
function normalize(p) { return String(p).replace(/\\/g, "/"); }

try { report.push("VERSION:" + app.version); }
catch (e) { report.push("VERSIONERR:" + e.toString()); }
report.push("HANDSHAKE:ok");

if (DO_PROJECT === "1") {
    try {
        var want = normalize(PRPROJ);
        var cur = (app.project && app.project.path) ? normalize(app.project.path) : "";
        if (cur !== want) { app.openDocument(PRPROJ); report.push("OPENED:" + PRPROJ); }
        else { report.push("ALREADY_OPEN:" + PRPROJ); }
    } catch (e2) { report.push("OPENERR:" + e2.toString()); }

    if (app.project && app.project.sequences &&
        app.project.sequences.numSequences > 0) {
        var ref = app.project.sequences[0];
        report.push("SEQCOUNT:" + app.project.sequences.numSequences);
        report.push("REF:" + ref.name);
        var method = "none";
        try {
            if (typeof ref.clone === "function") { ref.clone(); method = "clone"; }
        } catch (e3) { report.push("CLONEWARN:" + e3.toString()); }
        if (method === "none") {
            try {
                app.enableQE();
                var qeSeq = qe.project.getActiveSequence();
                if (qeSeq && typeof qeSeq.duplicate === "function") {
                    qeSeq.duplicate();
                    method = "qe";
                }
            } catch (e4) { report.push("QEWARN:" + e4.toString()); }
        }
        report.push("DUPMETHOD:" + method);
    } else {
        report.push("NOSEQ");
    }
}

var rf = new File(RESULT_FILE);
rf.encoding = "UTF-8";
rf.open("w");
rf.write(report.join("\n"));
rf.close();
"""


def build_probe_script(result_file: Path, prproj: Optional[Path] = None) -> str:
    """Build the ExtendScript host-probe used by the Premiere smoke test.

    Parameters
    ----------
    result_file : Path
        File the script writes its report to (the handshake the harness reads).
    prproj : Path or None, optional
        When given, the script also opens this project and probes the
        sequence-duplication call; when ``None`` it only reports the version
        and handshake.

    Returns
    -------
    str
        The ready-to-run ``.jsx`` source.
    """
    do_project = "1" if prproj is not None else "0"
    return (
        _PROBE_JS.replace("__PRPROJ__", es.js_string(str(prproj) if prproj else ""))
        .replace("__DOPROJ__", es.js_string(do_project))
        .replace("__RESULT__", es.js_string(str(result_file)))
    )


def probe_premiere_host(
    profile: ProjectProfile = DEFAULT_PROFILE, prproj: Optional[Path] = None
) -> str:
    """Run the host-probe script in Premiere; return the report it wrote.

    Uses the same :func:`animprod_core.dcc.extendscript.run_premiere` bridge as
    the real edit-export path, so a successful handshake means ``DoScriptFile``
    works on the installed Premiere. Nothing is saved.

    Parameters
    ----------
    profile : ProjectProfile, optional
        Supplies the Premiere app name to resolve.
    prproj : Path or None, optional
        A rough-cut project to also probe sequence duplication against.

    Returns
    -------
    str
        The contents of the result file Premiere wrote, or a fallback message.
    """
    result_file = es.SCRIPT_DIR / "prprobe.result.txt"
    if result_file.exists():
        result_file.unlink()
    script = build_probe_script(result_file, prproj)
    path = es.write_script("prprobe.jsx", script)
    app_name = _resolve_premiere_app(profile)
    es.run_premiere(path, app_name)
    if result_file.exists():
        return result_file.read_text(encoding="utf-8")
    return "(no result file written — check Premiere Pro)"
