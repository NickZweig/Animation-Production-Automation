#!/usr/bin/env bash
# Stage a shareable copy of the automation apps and zip it.
#
# Excludes the virtualenv, caches and logs, and refuses to build if a real
# Notion token is found in the tree -- the token belongs in
# ~/.animprod/prod_manager.json on each machine, never in the package.
set -euo pipefail
cd "$(dirname "$0")"

NAME="${1:-LizardsAutomation}"
STAGE="$(mktemp -d)/$NAME"
mkdir -p "$STAGE"

rsync -a \
  --exclude '.venv/' \
  --exclude '__pycache__/' \
  --exclude '*.pyc' \
  --exclude '.DS_Store' \
  --exclude 'launch.log' \
  --exclude '*.zip' \
  ./ "$STAGE/"

# Secret check: real Notion integration tokens start with these prefixes.
if grep -rIlE '(secret_[A-Za-z0-9]{20,}|ntn_[A-Za-z0-9]{20,})' "$STAGE" 2>/dev/null | grep -v 'package.sh'; then
  echo "ABORT: the files above look like they contain a real Notion token." >&2
  rm -rf "$(dirname "$STAGE")"
  exit 1
fi
echo "secret scan: clean"

# Re-sign the bundles: any change to their contents invalidates the signature.
for app in "$STAGE"/*.app; do
  [ -d "$app" ] || continue
  codesign --force --sign - "$app" 2>/dev/null && echo "signed: $(basename "$app")"
done

OUT="$PWD/$NAME.zip"
rm -f "$OUT"
# -y keeps symlinks, and the folder structure keeps the portable launchers working
( cd "$(dirname "$STAGE")" && zip -r -y -q "$OUT" "$NAME" )
rm -rf "$(dirname "$STAGE")"

echo "wrote $OUT ($(du -h "$OUT" | cut -f1))"
echo "The recipient must right-click -> Open the .app the first time (quarantine)."
