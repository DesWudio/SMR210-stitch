#!/bin/sh
# Standalone panorama re-centering tool.
#   ./run_recenter.sh                        open the GUI window
#   ./run_recenter.sh path/to/pano.jpg       open the GUI with an image loaded
#   ./run_recenter.sh --cli pano.jpg --yaw 30 -o out.jpg
set -e
DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)

if [ "$1" != "--cli" ]; then
    STITCH_EXTRA_IMPORT=tkinter
fi
. "$DIR/_launcher.sh"

if [ "$1" = "--cli" ]; then
    shift
    exec "$PY" "$DIR/recenter.py" "$@"
fi

exec "$PY" "$DIR/recenter_gui.py" "$@"
