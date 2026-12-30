#!/usr/bin/env bash
# Launch the Production Manager (GUI) using the local virtualenv.
set -euo pipefail
cd "$(dirname "$0")"

if [ ! -d ".venv" ]; then
  echo "Creating virtualenv…"
  python3 -m venv .venv
  .venv/bin/python -m pip install --upgrade pip
  # Editable install: brings in the runtime dependencies *and* the three
  # packages (animprod_core, lizards_automation, prod_manager) in one step.
  .venv/bin/python -m pip install -e .
fi

exec .venv/bin/python -m prod_manager gui "$@"
