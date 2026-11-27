#!/bin/sh
set -eu

mode=${1:?Use login, status, live, or turn}
source_dir=${2:?Pass the Linux path to the staged node, codex and check.mjs}
case "$mode" in
    login) set -- /bench/codex login --device-auth ;;
    status) set -- /bench/codex login status ;;
    live) set -- /bench/node /bench/check.mjs --authenticated --strict-profile --live ;;
    turn) set -- /bench/node /bench/check.mjs --authenticated --strict-profile --gateway-turn ;;
    login-rpc) set -- /bench/node /bench/check.mjs --authenticated --strict-profile --gateway-login ;;
    ready-rpc) set -- /bench/node /bench/check.mjs --authenticated --strict-profile --gateway-ready ;;
    *) echo "Unknown mode: $mode" >&2; exit 2 ;;
esac

umask 077
auth_dir="$HOME/.local/state/compare-v01-wsl-codex"
mkdir -p "$auth_dir"
chmod 700 "$auth_dir"
stage=$(mktemp -d)
trap 'rm -f "$stage/node" "$stage/codex" "$stage/check.mjs" "$stage/quota.mjs"; rmdir "$stage"' EXIT
cp "$source_dir/node" "$source_dir/codex" "$source_dir/check.mjs" "$stage/"
cp "$(dirname -- "$0")/quota.mjs" "$stage/"
chmod +x "$stage/node" "$stage/codex"

# Only the trusted Codex process uses guest networking. The named Codex
# permission profile denies command networking and /auth during live turns.
bwrap --unshare-user --unshare-pid --die-with-parent --clearenv \
    --ro-bind /usr /usr --symlink usr/bin /bin --symlink usr/lib /lib \
    --symlink usr/lib64 /lib64 --ro-bind "$stage" /bench --dev /dev \
    --proc /proc --tmpfs /tmp --ro-bind /etc/ssl/certs /etc/ssl/certs \
    --ro-bind /etc/resolv.conf /etc/resolv.conf --bind "$auth_dir" /auth \
    --setenv PATH /bench:/usr/bin --setenv HOME /tmp --setenv CODEX_HOME /auth \
    --setenv SSL_CERT_FILE /etc/ssl/certs/ca-certificates.crt \
    --chdir /tmp -- "$@"
