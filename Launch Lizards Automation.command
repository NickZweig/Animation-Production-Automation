#!/bin/bash
# Double-click this file to launch the Lizards Automation app.
# (Keep the Terminal window open while you use the app; closing it quits the app.)
cd "$(cd "$(dirname "$0")" && pwd)" || exit 1
clear
echo "Launching Lizards Automation…"
echo "(You can minimize this window. Closing it will quit the app.)"
echo
exec ./run.sh
