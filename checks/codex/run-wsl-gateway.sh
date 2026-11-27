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
if [ ! -s "$state/ca.pem" ] || [ ! -s "$state/key.pem" ]; then
    openssl req -x509 -newkey rsa:2048 -nodes -days 7 \
        -subj /CN=host.docker.internal -addext subjectAltName=DNS:host.docker.internal \
        -keyout "$state/key.pem" -out "$state/ca.pem" 2>/dev/null
fi
if [ ! -s "$state/token" ]; then
    openssl rand -hex 32 >"$state/token"
fi
if ! openssl x509 -checkend 0 -noout -in "$state/ca.pem" >/dev/null; then
    echo 'Admission certificate expired. Rotate the local key and certificate before restarting.' >&2
    exit 1
fi
exec python3 -B "$here/wsl_admission_gateway.py" --staged "$staged" \
    --certificate "$state/ca.pem" --key "$state/key.pem" \
    --token-file "$state/token" --port 18444
