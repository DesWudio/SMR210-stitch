#!/bin/sh
# Internal helper sourced by run.sh and run_gui.sh.
# Locates a Python interpreter that can actually import the dependencies in
# .deps/, so a mismatched system python3 (e.g. CommandLineTools 3.9) does not
# break the launcher. Sets STITCH_DIR, DEPS_DIR, PY and exports PYTHONPATH.
#
# Optional: set STITCH_EXTRA_IMPORT=tkinter in run_gui.sh to require tkinter.

STITCH_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
DEPS_DIR="$STITCH_DIR/.deps"

_launcher_candidates() {
    # Explicit override wins.
    if [ -n "${PYTHON:-}" ]; then
        printf '%s\n' "$PYTHON"
        return
    fi
    # Versioned names on PATH before the generic python3.
    for name in python3.13 python3.14 python3.12 python3.11 python3; do
        p=$(command -v "$name" 2>/dev/null) && printf '%s\n' "$p"
    done
    # WorkBuddy-managed runtimes (not necessarily on PATH in a plain terminal).
    for p in "$HOME"/.workbuddy/binaries/python/versions/*/bin/python3; do
        [ -x "$p" ] && printf '%s\n' "$p"
    done
    # Common Homebrew / Xcode CLI locations.
    for p in /opt/homebrew/bin/python3.1[1-9] /usr/local/bin/python3.1[1-9]; do
        [ -x "$p" ] && printf '%s\n' "$p"
    done
    [ -x /usr/bin/python3 ] && printf '%s\n' /usr/bin/python3
}

_launcher_imports='import numpy, cv2, PIL, piexif'
[ -n "${STITCH_EXTRA_IMPORT:-}" ] && _launcher_imports="$_launcher_imports, $STITCH_EXTRA_IMPORT"

_launcher_find_python() {
    if [ -n "${PYTHON:-}" ]; then
        printf '%s\n' "$PYTHON"
        return
    fi
    candidates=$(_launcher_candidates)
    if [ -d "$DEPS_DIR" ]; then
        found=$(printf '%s\n' "$candidates" | while IFS= read -r p; do
            [ -x "$p" ] || continue
            if PYTHONPATH="$DEPS_DIR" "$p" -c "$_launcher_imports" >/dev/null 2>&1; then
                printf '%s\n' "$p"
                break
            fi
        done)
        [ -n "$found" ] && { printf '%s\n' "$found"; return; }
    fi
    # No compatible interpreter with .deps: fall back to first available python3.
    printf '%s\n' "$candidates" | head -n 1
}

PY=$(_launcher_find_python)
[ -z "$PY" ] && PY=python3
export PYTHONPATH="$DEPS_DIR${PYTHONPATH:+:$PYTHONPATH}"
