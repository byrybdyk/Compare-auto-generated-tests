#!/bin/sh
set -eu

staged=${1:?Pass the Linux directory with node, codex and check.mjs}
here=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
state="$HOME/.local/state/compare-v01-admission-gateway"
umask 077
mkdir -p "$state"
chmod 700 "$state"
exec 9>"$state/lock"
if ! flock -n 9; then
    echo 'WSL admission gateway is already running.' >&2
    exit 1
fi
sh "$here/gateway-certificate.sh" "$state" "${2:-}"
if [ ! -s "$state/token" ]; then
    openssl rand -hex 32 >"$state/token"
fi
exec python3 -B "$here/wsl_admission_gateway.py" --staged "$staged" \
    --certificate "$state/ca.pem" --key "$state/key.pem" \
    --token-file "$state/token" --port 18444
