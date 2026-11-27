#!/bin/sh
set -eu

source_dir=${1:?Pass the Linux path to a directory with node, codex and check.mjs}
stage=$(mktemp -d)
trap 'rm -f "$stage/node" "$stage/codex" "$stage/check.mjs"; rmdir "$stage"' EXIT
cp "$source_dir/node" "$source_dir/codex" "$source_dir/check.mjs" "$stage/"
chmod +x "$stage/node" "$stage/codex"

bwrap --unshare-user --unshare-net --die-with-parent --clearenv \
    --ro-bind /usr /usr --symlink usr/bin /bin --symlink usr/lib /lib \
    --symlink usr/lib64 /lib64 --ro-bind "$stage" /bench --dev /dev \
    --proc /proc --tmpfs /tmp --setenv PATH /bench:/usr/bin --setenv HOME /tmp \
    --chdir /tmp -- /bench/node /bench/check.mjs --offline-tools --strict-profile
