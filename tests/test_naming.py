"""Unit tests for filename parsing, building, and version resolution."""

from __future__ import annotations

from animprod_core.naming import build_name, next_version, parse_name


def test_shot_code_and_version() -> None:
    """A canonical name yields its shot code and version."""
    p = parse_name("LIZARDS_SH_A00005_V01.tvpp", "LIZARDS")
    assert p.shot_code == "A00005"
    assert p.version == 1


def test_sub_shot_letter_kept() -> None:
    """A trailing asset letter is preserved alongside the shot code."""
    p = parse_name("LIZARDS_SH_A00020A_V02.tvpp", "LIZARDS")
    assert (p.shot_code, p.asset_letter) == ("A00020", "A")


def test_five_digit_code_is_not_a_frame() -> None:
    """A five-digit shot code is not mistaken for a frame number."""
    p = parse_name("SH_A00028.aep", "LIZARDS")
    assert (p.shot_code, p.frame) == ("A00028", None)


def test_frame_number_parsed() -> None:
    """A frame suffix parses into the frame field."""
    p = parse_name("SH_A00005_L001.jpg", "LIZARDS")
    assert (p.shot_code, p.frame) == ("A00005", 1)


def test_legacy_sh_form() -> None:
    """The legacy ``SH00037`` form resolves its numeric code and matches shots."""
    p = parse_name("LIZARDS_SH00037_NZ_V01.tvpp", "LIZARDS")
    assert (p.shot_code, p.numeric_code) == (None, "00037")
    assert p.matches("A00037") is True
    assert p.matches("A00038") is False


def test_legacy_version_and_initials() -> None:
    """A legacy name exposes its version and initials."""
    p = parse_name("LIZARDS_A00034_01NZ.aep", "LIZARDS")
    assert (p.version, p.initials) == (1, "NZ")


def test_build_name() -> None:
    """Building a canonical name round-trips the parts."""
    assert build_name("LIZARDS", "A00005", 3, ".aep") == "LIZARDS_SH_A00005_V03.aep"


def test_next_version() -> None:
    """The next version is one past the highest existing version."""
    names = ["LIZARDS_SH_A00016_V01.tvpp", "LIZARDS_SH_A00016_V02.tvpp"]
    assert next_version(names, "LIZARDS") == 3
