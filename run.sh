#!/bin/sh
# Convenience launcher: uses the project-local .deps directory when present.
set -e
DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
PY=${PYTHON:-python3}
command -v "$PY" >/dev/null 2>&1 || PY=python3
if [ -d "$DIR/.deps" ]; then
    PYTHONPATH="$DIR/.deps${PYTHONPATH:+:$PYTHONPATH}"
    export PYTHONPATH
fi
exec "$PY" "$DIR/stitch.py" "$@"
