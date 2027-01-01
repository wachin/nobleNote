#!/bin/sh
# Run nobleNote from this repository.
REPO_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd) || exit 1
PYTHON=${PYTHON:-/usr/bin/python3}
[ -x "$PYTHON" ] || PYTHON=python3
exec env PYTHONPATH="$REPO_DIR/src" "$PYTHON" -m noblenote "$@"
