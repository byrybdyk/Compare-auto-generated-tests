#!/bin/sh
set -eu

root=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
state=$(mktemp -d)
trap 'rm -f "$state/ca.pem" "$state/key.pem" "$state/request.pem" "$state/token"; rmdir "$state"' EXIT

printf '%s\n' sample-token >"$state/token"
sh "$root/checks/codex/gateway-certificate.sh" "$state"
key=$(sha256sum "$state/key.pem")
cert=$(sha256sum "$state/ca.pem")
sh "$root/checks/codex/gateway-certificate.sh" "$state"
test "$cert" = "$(sha256sum "$state/ca.pem")"

openssl req -new -key "$state/key.pem" -subj /CN=host.docker.internal -out "$state/request.pem"
openssl x509 -req -in "$state/request.pem" -signkey "$state/key.pem" \
    -not_before 19990101000000Z -not_after 20000101000000Z -out "$state/ca.pem" 2>/dev/null
if openssl x509 -checkend 0 -noout -in "$state/ca.pem"; then
    echo 'Fixture certificate should have expired' >&2
    exit 1
fi

sh "$root/checks/codex/gateway-certificate.sh" "$state"
openssl verify -CAfile "$state/ca.pem" -verify_hostname host.docker.internal "$state/ca.pem"
test "$key" = "$(sha256sum "$state/key.pem")"
test "$(cat "$state/token")" = sample-token

cert=$(sha256sum "$state/ca.pem")
sh "$root/checks/codex/gateway-certificate.sh" "$state" --renew
test "$cert" != "$(sha256sum "$state/ca.pem")"
test "$key" = "$(sha256sum "$state/key.pem")"
echo 'Gateway certificate bootstrap, expiry and explicit renewal passed'
