#!/bin/sh
# GUI launcher: picks a Python compatible with .deps/ and tkinter, then runs gui.py.
set -e
STITCH_EXTRA_IMPORT=tkinter
. "$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)/_launcher.sh"
exec "$PY" "$STITCH_DIR/gui.py" "$@"
