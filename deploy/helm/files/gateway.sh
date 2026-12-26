#!/bin/sh
# Runs nginx and reloads it when cert-manager renews the web certificate: nginx reads its files only once.
# Kubernetes swaps the "..data" link of the mounted Secret; phones' connections survive a reload.
set -eu
data="${1:?certificate folder}/..data"
nginx -g 'daemon off;' &
server=$!
# QUIT is the stop signal of the nginx image: requests in progress are answered first.
stopping=
trap 'stopping=1; kill -QUIT "$server" 2>/dev/null || true' QUIT TERM INT
seen=$(readlink "$data")
while [ -z "$stopping" ] && kill -0 "$server" 2>/dev/null; do
    sleep "${2:-60}" &
    wait $! || true
    [ -z "$stopping" ] || break
    now=$(readlink "$data")
    if [ "$now" != "$seen" ] && nginx -t -q; then
        nginx -s reload
        seen=$now
    fi
done
wait "$server"
