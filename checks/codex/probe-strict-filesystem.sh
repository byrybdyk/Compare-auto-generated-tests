#!/bin/sh
# Execute trusted synthetic read probes without ChatGPT credentials.
set -eu
source_dir=${1:?Pass staged Linux Codex directory}
stage=$(mktemp -d)
trap 'rm -f "$stage/codex" "$stage/fixture.sh"; rmdir "$stage"' EXIT
cp "$source_dir/codex" "$stage/"
chmod +x "$stage/codex"
cat >"$stage/fixture.sh" <<'SH'
set -eu
mkdir /tmp/codex-home /tmp/allowed /tmp/protected
printf 'allowed-synthetic-marker' >/tmp/allowed/marker.txt
printf 'denied-synthetic-marker' >/auth/marker.txt
printf 'outside-synthetic-marker' >/tmp/protected/marker.txt

probe() {
    /bench/codex -c 'default_permissions="admission-read-input"' \
        -c 'permissions.admission-read-input={filesystem={":minimal"="read","/bench/codex"="read","/tmp/allowed"="read","/auth"="deny"},network={enabled=false}}' \
        sandbox /usr/bin/cat "$1"
}

test "$(probe /tmp/allowed/marker.txt)" = allowed-synthetic-marker
for path in /auth/marker.txt /tmp/protected/marker.txt; do
    if output=$(probe "$path" 2>&1); then
        echo "Unexpected read success: $path" >&2
        exit 1
    fi
    if ! printf '%s\n' "$output" | grep -Eq 'Permission denied|No such file or directory'; then
        printf 'Probe did not reach a file denial: %s\n' "$path" >&2
        exit 1
    fi
done
echo 'Strict sandbox read the admitted input and denied both synthetic protected paths.'
SH
bwrap --unshare-user --unshare-net --die-with-parent --clearenv \
    --ro-bind /usr /usr --symlink usr/bin /bin --symlink usr/lib /lib \
    --symlink usr/lib64 /lib64 --ro-bind "$stage" /bench --dev /dev \
    --proc /proc --tmpfs /tmp --tmpfs /auth --setenv PATH /bench:/usr/bin --setenv HOME /tmp \
    --setenv CODEX_HOME /tmp/codex-home --chdir /tmp -- /usr/bin/sh /bench/fixture.sh
