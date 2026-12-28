"""Entry point: ``python -m prod_manager`` (CLI) / ``... gui`` (window)."""

from __future__ import annotations

import sys


def main() -> int:
    if len(sys.argv) > 1 and sys.argv[1] == "gui":
        from .gui.app import run
        return run(sys.argv[2:])
    from .cli import main as cli_main
    return cli_main()


if __name__ == "__main__":
    sys.exit(main())
