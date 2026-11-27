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

isolated() {
    /bench/codex -c 'default_permissions="admission-read-input"' \
        -c 'permissions.admission-read-input={filesystem={":minimal"="read","/bench/codex"="read","/tmp/allowed"="read","/auth"="deny"},network={enabled=false}}' \
        sandbox "$@"
}

test "$(isolated /usr/bin/cat /tmp/allowed/marker.txt)" = allowed-synthetic-marker
for path in /auth/marker.txt /tmp/protected/marker.txt; do
    if output=$(isolated /usr/bin/cat "$path" 2>&1); then
        echo "Unexpected read success: $path" >&2
        exit 1
    fi
    if ! printf '%s\n' "$output" | grep -Eq 'Permission denied|No such file or directory'; then
        printf 'Probe did not reach a file denial: %s\n' "$path" >&2
        exit 1
    fi
done
echo 'Strict sandbox read the admitted input and denied both synthetic protected paths.'

/usr/bin/python3 -m http.server 18447 --bind 127.0.0.1 >/dev/null 2>&1 &
listener=$!
trap 'kill "$listener" 2>/dev/null || true' EXIT HUP INT TERM
/usr/bin/python3 -c '
import socket, time
for _ in range(20):
    try:
        with socket.create_connection(("127.0.0.1", 18447), timeout=0.1):
            break
    except OSError:
        time.sleep(0.05)
else:
    raise SystemExit("fixture listener is unavailable outside the command sandbox")
'
isolated /usr/bin/python3 -c '
import socket
try:
    connection = socket.create_connection(("127.0.0.1", 18447), timeout=1)
except OSError:
    print("Strict sandbox cannot reach the synthetic listener.")
else:
    connection.close()
    raise SystemExit("Unexpected network access")
'
SH
bwrap --unshare-user --unshare-net --die-with-parent --clearenv \
    --ro-bind /usr /usr --symlink usr/bin /bin --symlink usr/lib /lib \
    --symlink usr/lib64 /lib64 --ro-bind "$stage" /bench --dev /dev \
    --proc /proc --tmpfs /tmp --tmpfs /auth --setenv PATH /bench:/usr/bin --setenv HOME /tmp \
    --setenv CODEX_HOME /tmp/codex-home --chdir /tmp -- /usr/bin/sh /bench/fixture.sh
