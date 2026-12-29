"""Parsing and building production filenames.

Real projects drift. On *Lizards* the same kind of file appears as
``LIZARDS_SH_A00005_V01.tvpp``, ``LIZARDS_ANIMATIC_SH_A00005_V01.tvpp``,
``LIZARDS_SH_A00035_NZ_V01.aep``, ``LIZARDS_A00034_01NZ.aep``,
``SH_A00028.aep`` and ``test.aep``. The parser below is deliberately lenient
-- it pulls out whatever it can recognise (shot code, version, artist
initials, tags, frame number) and reports the rest -- while
:func:`build_name` emits the single canonical form.

Nothing here touches the filesystem; it is pure string work so it can be
unit-tested and reused by the organise rules and the scaffolder alike.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional

# Shot codes come in three forms, tried in this order:
#   1. SH_A00005 / SH-A00005   -- explicit prefix + lettered code
#   2. A00005 / A00036B        -- bare lettered code, optional sub-shot letter
#   3. SH00037                 -- older prefix + digits, no letter
# Form 2 must not fire inside form 3: "SH00037" would otherwise read as the
# code "H00037", inventing a shot that does not exist.
SHOT_CODE_PREFIXED_RE = re.compile(r"SH[_-]?(?P<code>[A-Za-z]\d{5})(?P<asset>[A-Za-z])?(?![0-9])")
SHOT_CODE_BARE_RE = re.compile(
    r"(?<![A-Za-z0-9])(?P<code>[A-Za-z]\d{5})(?P<asset>[A-Za-z])?(?![0-9])"
)
SHOT_CODE_NUMERIC_RE = re.compile(r"SH[_-]?(?P<num>\d{5})(?![0-9])")

# Kept for callers that just want "does this look like a shot code at all".
SHOT_CODE_RE = SHOT_CODE_BARE_RE

# Explicit version: V01 / v001 / _V2
VERSION_RE = re.compile(r"[_-]?[vV](?P<n>\d{1,4})(?![0-9])")

# Legacy trailing form: _01NZ / _02 followed by initials, right before the
# extension (LIZARDS_A00034_01NZ.aep, LIZARDS_BG_12_01NZ.tif).
LEGACY_VERSION_RE = re.compile(r"_(?P<n>\d{2})(?P<initials>[A-Za-z]{1,4})?$")

# Frame number: trailing _001 / .0001 / _L003 on a sequence file.
FRAME_RE = re.compile(r"[_.](?:[A-Za-z]{0,2})(?P<frame>\d{3,5})$")

# Words that are meaningful tags rather than noise.
DEFAULT_TAGS = ("ANIMATIC", "ROUGH", "CLEAN", "COLOR", "COMP", "SMEAR", "TEST", "BG")


@dataclass
class ParsedName:
    """What could be recognised in one filename."""

    raw: str
    stem: str
    ext: str                                  # lowercase, includes the dot
    shot_code: Optional[str] = None           # base code, no SH_ prefix
    asset_letter: Optional[str] = None
    numeric_code: Optional[str] = None        # legacy "SH00037" form
    version: Optional[int] = None
    version_style: str = ""                   # "V" | "legacy" | ""
    initials: Optional[str] = None
    frame: Optional[int] = None
    tags: List[str] = field(default_factory=list)
    project: Optional[str] = None

    @property
    def is_frame(self) -> bool:
        """Whether this name carries a frame number."""
        return self.frame is not None

    @property
    def has_shot(self) -> bool:
        """Whether this name identifies a shot (modern or legacy form)."""
        return self.shot_code is not None or self.numeric_code is not None

    def matches(self, code: str) -> bool:
        """True when this name refers to shot ``code`` (either naming form)."""
        if self.shot_code:
            return self.shot_code == code.upper()
        if self.numeric_code:
            # "SH00037" names the same shot as "SH_A00037" -- compare digits.
            return code[1:] == self.numeric_code
        return False

    def describe(self) -> str:
        """Return a short human summary of the parsed name's components."""
        bits = []
        if self.shot_code:
            bits.append(f"shot {self.shot_code}{self.asset_letter or ''}")
        elif self.numeric_code:
            bits.append(f"shot #{self.numeric_code} (legacy SH form)")
        if self.version is not None:
            bits.append(f"v{self.version:02d}")
        if self.frame is not None:
            bits.append(f"frame {self.frame}")
        if self.initials:
            bits.append(f"by {self.initials}")
        if self.tags:
            bits.append("tags: " + ",".join(self.tags))
        return "; ".join(bits) or "unrecognised"


def parse_name(name: str, project_token: Optional[str] = None,
               tags: Optional[List[str]] = None) -> ParsedName:
    """Parse a filename (or folder name) as leniently as possible."""
    path = Path(name)
    ext = path.suffix.lower()
    stem = path.stem if ext else path.name
    parsed = ParsedName(raw=name, stem=stem, ext=ext)

    upper = stem.upper()
    if project_token and upper.startswith(project_token.upper()):
        parsed.project = project_token

    for tag in (tags or DEFAULT_TAGS):
        # Match as a whole underscore-delimited token, not a substring, so
        # "BG" doesn't fire on "BGS_OLD" and "TEST" doesn't fire on "TESTA".
        if re.search(rf"(?:^|[_\-]){re.escape(tag)}(?:$|[_\-])", upper):
            parsed.tags.append(tag)

    frame_match = FRAME_RE.search(stem)
    version_match = VERSION_RE.search(stem)

    shot_match = SHOT_CODE_PREFIXED_RE.search(stem) or SHOT_CODE_BARE_RE.search(stem)
    if shot_match:
        parsed.shot_code = shot_match.group("code").upper()
        parsed.asset_letter = (shot_match.group("asset") or "").upper() or None
    else:
        numeric_match = SHOT_CODE_NUMERIC_RE.search(stem)
        if numeric_match:
            parsed.numeric_code = numeric_match.group("num")
            shot_match = numeric_match

    if version_match:
        parsed.version = int(version_match.group("n"))
        parsed.version_style = "V"
    else:
        legacy = LEGACY_VERSION_RE.search(stem)
        # A legacy "_01NZ" tail and a frame tail are the same shape; a file
        # that parses as a frame is treated as a frame, not as version 1.
        if legacy and not frame_match:
            parsed.version = int(legacy.group("n"))
            parsed.version_style = "legacy"
            parsed.initials = (legacy.group("initials") or "").upper() or None

    if frame_match:
        # "SH_A00028" ends in five digits too -- a tail that overlaps the shot
        # code is part of the code, not a frame number.
        overlaps_shot = shot_match is not None and frame_match.start() < shot_match.end()
        after_version = (
            version_match is not None and frame_match.start() >= version_match.start()
        )
        if not overlaps_shot and not after_version:
            parsed.frame = int(frame_match.group("frame"))

    if parsed.initials is None:
        # Initials can also trail the version: LIZARDS_SH_A00035_NZ_V01
        initials_match = re.search(r"_(?P<i>[A-Z]{2,3})_[vV]\d", stem)
        if initials_match:
            parsed.initials = initials_match.group("i")

    return parsed


def build_name(
    project_token: str,
    shot_code: str,
    version: int,
    ext: str,
    shot_prefix: str = "SH_",
    tag: str = "",
    initials: str = "",
    version_digits: int = 2,
) -> str:
    """Emit the canonical filename: ``LIZARDS_SH_A00005_V01.tvpp``."""
    parts = [p for p in (project_token, tag, f"{shot_prefix}{shot_code}") if p]
    if initials:
        parts.append(initials)
    parts.append(f"V{version:0{version_digits}d}")
    if ext and not ext.startswith("."):
        ext = "." + ext
    return "_".join(parts) + ext


def next_version(existing: List[str], project_token: Optional[str] = None) -> int:
    """Highest version present in ``existing`` + 1 (1 when none parse)."""
    highest = 0
    for name in existing:
        parsed = parse_name(name, project_token)
        if parsed.version is not None:
            highest = max(highest, parsed.version)
    return highest + 1


def highest_version_file(paths: List[Path], project_token: Optional[str] = None) -> Optional[Path]:
    """Pick the highest-versioned file, falling back to newest mtime on ties."""
    if not paths:
        return None
    best: Optional[Path] = None
    best_key = (-1, -1.0)
    for path in paths:
        parsed = parse_name(path.name, project_token)
        version = parsed.version if parsed.version is not None else 0
        try:
            mtime = path.stat().st_mtime
        except OSError:
            mtime = 0.0
        key = (version, mtime)
        if key > best_key:
            best, best_key = path, key
    return best
