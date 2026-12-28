#!/usr/bin/env bash
# Double-clickable launcher. Terminal already has the file-access permissions
# an unsigned .app bundle is denied under ~/Desktop, so this is the reliable
# one-click route.
cd "$(dirname "$0")"
./run_prod_manager.sh
