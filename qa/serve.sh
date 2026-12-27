#!/bin/bash
set -eu
root="$1"
shift
(cd "$root" && exec env PYTHONDONTWRITEBYTECODE=1 python3 -m backend --port 8061) &
pid=$!
trap 'kill "$pid" 2>/dev/null || true; wait "$pid" || true' EXIT
for i in {1..100}; do
    kill -0 "$pid"
    if curl -fs http://127.0.0.1:8061/api/health >/dev/null; then
        "$@"
        exit 0
    fi
    sleep .1
done
echo "Local server failed to start" >&2
exit 1
