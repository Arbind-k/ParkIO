#!/bin/bash
# Use a Linux desktop's X11 environment or an isolated CI display.
set -eu
tmpdir=$(mktemp -d)
id=""
cleanup_display() {
    if test -n "$id"; then
        kill "$id" 2>/dev/null || true
        wait "$id" || true
    fi
    rm -rf -- "$tmpdir"
}
trap cleanup_display EXIT
if test -z "${DISPLAY:-}"; then
    export DISPLAY=127.0.0.1:$((100 + RANDOM % 200))
    export XAUTHORITY="$tmpdir/auth"
    touch "$XAUTHORITY"
    xauth add "$DISPLAY" . "$(mcookie)"
    /usr/lib/xorg/Xorg ":${DISPLAY##*:}" -auth "$XAUTHORITY" -nolisten local -nolisten unix -listen tcp -noreset -novtswitch -sharevts >/dev/null 2>&1 &
    id=$!
    sleep .4
    kill -0 "$id"
fi
export XDG_CACHE_HOME="$tmpdir/cache" XDG_DATA_HOME="$tmpdir/data" XDG_CONFIG_HOME="$tmpdir/config"
export WEBKIT_DISABLE_DMABUF_RENDERER=1 LIBGL_ALWAYS_SOFTWARE=1
"$@"
