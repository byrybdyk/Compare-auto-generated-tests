#!/bin/sh
set -eu

state=${1:?Pass the private gateway state directory}
renew=${2:-}
umask 077

if [ "$renew" != '--renew' ] && [ -s "$state/key.pem" ] &&
    openssl x509 -checkend 300 -noout -in "$state/ca.pem" >/dev/null 2>&1; then
    exit 0
fi

pending=$(mktemp -d "$state/tls.XXXXXXXX")
trap 'rm -f "$pending/key.pem" "$pending/ca.pem"; rmdir "$pending"' EXIT

if [ ! -s "$state/key.pem" ]; then
    openssl genrsa -out "$pending/key.pem" 2048
    mv "$pending/key.pem" "$state/key.pem"
fi

openssl req -x509 -new -key "$state/key.pem" -days 7 \
    -subj /CN=host.docker.internal -addext subjectAltName=DNS:host.docker.internal \
    -out "$pending/ca.pem"
mv "$pending/ca.pem" "$state/ca.pem"
