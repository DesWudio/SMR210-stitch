#!/bin/sh
# GUI launcher: uses the single project-local dependency directory .deps
set -e
DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
PY=${PYTHON:-python3}
command -v "$PY" >/dev/null 2>&1 || PY=python3
if [ -d "$DIR/.deps" ]; then
    PYTHONPATH="$DIR/.deps${PYTHONPATH:+:$PYTHONPATH}"
    export PYTHONPATH
fi
if ! "$PY" -c 'import tkinter' >/dev/null 2>&1; then
    echo "当前 Python 缺少 tkinter，无法启动 GUI；命令行工具仍可使用 ./run.sh。" >&2
    exit 1
fi
exec "$PY" "$DIR/gui.py" "$@"
