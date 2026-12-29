"""Qt application entry point."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import List, Optional

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from animprod_core.config import CoreConfig

from .main_window import MainWindow

# Paths are relative to prod_manager/gui/, so the repo root is two levels up.
# Setting the window icon matters even when launched from the .command: the
# Dock icon otherwise falls back to the generic Python rocket.
ICON_CANDIDATES = ("../appicon.png", "../../lizard_icon.png")


def run(argv: Optional[List[str]] = None) -> int:
    """Launch the Production Manager window and run the Qt event loop.

    Parameters
    ----------
    argv : list of str, optional
        Extra Qt arguments to forward to ``QApplication``.

    Returns
    -------
    int
        The Qt application's exit code.
    """
    app = QApplication(sys.argv[:1] + list(argv or []))
    app.setApplicationName("Lizards Production Manager")

    here = Path(__file__).resolve().parent
    for candidate in ICON_CANDIDATES:
        icon_path = (here / candidate).resolve()
        if icon_path.exists():
            app.setWindowIcon(QIcon(str(icon_path)))
            break

    window = MainWindow(CoreConfig.load("prod_manager"))
    window.show()
    return app.exec()
