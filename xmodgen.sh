#!/bin/sh
# xmod Generator launcher for Linux / macOS
HERE="$(cd "$(dirname "$0")" && pwd)"
PYTHONPATH="$HERE${PYTHONPATH:+:$PYTHONPATH}" exec python3 -m xmodgen "$@"
