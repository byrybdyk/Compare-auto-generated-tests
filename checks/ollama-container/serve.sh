#!/bin/bash
# Official image, unprivileged PID1 supervisor and read-only cleanup evidence.
set -u
set -o pipefail
umask 022
instance=$(cat /proc/sys/kernel/random/uuid) || exit 1
started_at=$(date -u +%Y-%m-%dT%H:%M:%S.%NZ)
gpu=$(nvidia-smi --query-gpu=name --format=csv,noheader) || exit 1
driver=$(nvidia-smi --query-gpu=driver_version --format=csv,noheader) || exit 1
printf '{"os":"%s","gpu":"%s","driver":"%s","mode":"CUDA via Docker GPU-PV; actual per-run offload retained in runtime"}\n' "$(uname -srmo)" "$gpu" "$driver" > /state/environment.tmp
mv /state/environment.tmp /state/environment.json
mkfifo /tmp/ollama-log-pipe
tee /tmp/ollama-server.log < /tmp/ollama-log-pipe &
logger=$!
ollama serve > /tmp/ollama-log-pipe 2>&1 &
server=$!
observe() {
  local idle=0 runners now aborted valid idle_seconds
  while kill -0 "$server" 2>/dev/null; do
    now=$(date -u +%Y-%m-%dT%H:%M:%S.%NZ)
    if runners=$(ps -eo pid=,comm=,args= | awk '$2=="llama-server" || ($2=="ollama" && $0 ~ / runner /) {printf "%s%s",sep,$1;sep=","}'); then
      valid=true
      if [ -z "$runners" ]; then idle=$((idle+1)); else idle=0; fi
    else
      valid=false; idle=0; runners=''
    fi
    aborted=$(tail -n 300 /tmp/ollama-server.log | grep 'msg="Load failed"' | grep 'sha256-4a188102020e9c9530b687fd6400f775c45e90a0d7baafe65bd0a36963fbb7ba' | grep 'context canceled' | tail -n 1 | sed -n 's/^time=\([^ ]*\).*/\1/p')
    idle_seconds=$(awk -v n="$idle" 'BEGIN {print (n>0?(n-1)/10:0)}') || { valid=false; idle_seconds=0; }
    printf '{"schema":1,"platform":"docker","version":"0.40.18","instance":"%s","started_at":"%s","observation_valid":%s,"observed_at":"%s","server_alive":true,"server_pid":%s,"runner_pids":[%s],"idle_seconds":%s,"load_aborted_at":"%s"}\n' "$instance" "$started_at" "$valid" "$now" "$server" "$runners" "$idle_seconds" "$aborted" > /state/status.tmp
    mv /state/status.tmp /state/status.json
    sleep 0.1
  done
}
observe &
observer=$!
cleanup() {
  trap - EXIT
  kill -TERM "$server" 2>/dev/null || true
  wait "$server" 2>/dev/null || true
  kill "$observer" "$logger" 2>/dev/null || true
}
trap cleanup EXIT
trap 'exit 143' TERM INT
wait "$server"
exit $?
