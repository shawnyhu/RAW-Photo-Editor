#!/bin/sh
# SPDX-License-Identifier: GPL-3.0-or-later
# Start a separate Blender process. The settings also reach its export workers.
set -eu
app=/Applications/Blender.app
if [ "$#" -gt 0 ]; then
    case "$1" in
        *.app|*.app/) app=${1%/}; shift ;;
    esac
fi
binary="$app/Contents/MacOS/Blender"
if [ ! -x "$binary" ]; then
    printf 'Cannot find Blender in "%s". Pass the path to Blender.app as the first argument.\n' "$app" >&2
    exit 1
fi
export SPEKTRAFILM_SCRATCH_STORAGE=shared
export SPEKTRAFILM_PASS_TIMING=split
exec "$binary" "$@"
