"""Unit tests for :mod:`lizards_automation.models` derived properties.

Covers ``Shot.comp_status`` — the Notion-derived compositing status surfaced
as the "Comp Status" column in the Lizards shot table (issue #60).
"""

from __future__ import annotations

from pathlib import Path

from lizards_automation.models import CompStatus, NotionInfo, Shot


def _shot(ae_comp_value: str = "", queue_value: str = "") -> Shot:
    """Build a shot carrying the given Notion status values.

    Parameters
    ----------
    ae_comp_value : str, optional
        Raw value of the Notion ``AE_COMP`` column.
    queue_value : str, optional
        Raw value of the Notion ``READY FOR COMP`` column.

    Returns
    -------
    Shot
        A shot whose ``notion`` snapshot carries the supplied values.
    """
    return Shot(
        base_code="A00001",
        folder=Path("/tmp/SH_A00001"),
        notion=NotionInfo(ae_comp_value=ae_comp_value, queue_value=queue_value),
    )


def test_comp_status_done_when_ae_comp_done() -> None:
    """``AE_COMP == Done`` yields ``CompStatus.DONE``."""
    assert _shot(ae_comp_value="Done").comp_status is CompStatus.DONE


def test_comp_status_in_progress_when_ae_comp_in_progress() -> None:
    """``AE_COMP == In progress`` yields ``CompStatus.IN_PROGRESS``."""
    assert _shot(ae_comp_value="In progress").comp_status is CompStatus.IN_PROGRESS


def test_comp_status_ready_when_queue_done() -> None:
    """``READY FOR COMP == Done`` (AE_COMP unset) yields ``CompStatus.READY``."""
    assert _shot(queue_value="Done").comp_status is CompStatus.READY


def test_comp_status_in_progress_when_queue_in_progress() -> None:
    """``READY FOR COMP == In progress`` yields ``CompStatus.IN_PROGRESS``."""
    assert _shot(queue_value="In progress").comp_status is CompStatus.IN_PROGRESS


def test_comp_status_not_ready_when_nothing_set() -> None:
    """No status values yields ``CompStatus.NOT_READY``."""
    assert _shot().comp_status is CompStatus.NOT_READY


def test_comp_status_ae_comp_wins_over_queue() -> None:
    """``AE_COMP`` takes precedence over ``READY FOR COMP``."""
    shot = _shot(ae_comp_value="Done", queue_value="In progress")
    assert shot.comp_status is CompStatus.DONE
