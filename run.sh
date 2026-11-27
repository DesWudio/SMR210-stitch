#!/bin/sh
# CLI launcher: picks a Python compatible with .deps/ and runs stitch.py.
set -e
. "$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)/_launcher.sh"
exec "$PY" "$STITCH_DIR/stitch.py" "$@"
