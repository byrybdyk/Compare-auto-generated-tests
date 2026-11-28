# Ollama technical pilot #17

Historical Windows baseline. Current deployment uses [Compose Ollama](../ollama-container/README.md).
Native binaries remain, but serve/observer were stopped after #20. Commands
below describe the original pilot, not the current launch requirement.

This is synthetic engineering evidence, separate from scientific runs.
Selection criteria are frozen in [criteria.md](criteria.md).
Measured comparison, selection and limitations: [report.md](report.md).
Generated Python is parsed/compiled only, never executed here.

## Pinned Windows installation

Official portable release:
https://github.com/ollama/ollama/releases/tag/v0.40.18

Download `ollama-windows-amd64.zip` and `sha256sum.txt` from that release
into `.local/ollama-v0.40.18/`. Verified archive SHA-256:
`ca97292ac1e9acc77fcf473bb2741fa6acd12e3798f261b419680068b7cc4c16`.
Executable Authenticode signature: Valid, Ollama Inc.
Extract into `.local/ollama-v0.40.18/bin/`.

```powershell
[Environment]::SetEnvironmentVariable('OLLAMA_MODELS', 'E:\Ollama\models', 'User')
./checks/ollama/start.ps1
```

The portable installation does not install an automatic startup service.
After reboot run this script explicitly; actual reboot acceptance remains
unverified until performed. Never put model weights on C: or bind 0.0.0.0.
The initial server was started with the same settings except NO_CLOUD;
cloud was never called. Use NO_CLOUD on subsequent launches.

In another shell:

```powershell
$env:OLLAMA_HOST = '127.0.0.1:11434'
./.local/ollama-v0.40.18/bin/ollama.exe pull qwen2.5-coder:7b
./.local/ollama-v0.40.18/bin/ollama.exe pull qwen2.5-coder:3b
docker compose cp checks/ollama/pilot.py web:/tmp/ollama-pilot.py
docker compose exec -T web python /tmp/ollama-pilot.py
docker compose cp web:/tmp/ollama-pilot .local/ollama-v0.40.18/results
```

The output directory must be empty. On a repeat set `PILOT_OUTPUT` inside
the container to a new directory and copy that directory out separately.
Original cancellation evidence predates explicit active markers; strengthened
follow-up evidence is preserved in `results/cancel-v2/results.jsonl`.

Run `monitor.ps1` separately during measurements. Stop it by creating
`.local/ollama-v0.40.18/stop-monitor`. CPU is cumulative process seconds;
derive utilization from consecutive samples and 16 logical processors.
VRAM is total host usage, not a per-process allocation. RAM includes
process working sets/private bytes and host free physical memory.

Measured initial environment: Windows 11 Pro 10.0.26300.9974 x64,
Ryzen 7 5700X (8 cores/16 threads), visible RAM 33473780 KiB,
free RAM 9578044 KiB; RTX 2060 6144 MiB, NVIDIA 610.88,
CUDA driver API 13.3. Initial GPU usage 3925 MiB, 17% utilization;
desktop apps include Edge, Zed, Wallpaper Engine and Steam.
Disk E: 558382223360 bytes free; C: 48570462208 bytes free.
Docker Desktop 4.96.0, Engine 29.9.1, Compose 5.6.0,
WSL 3.0.5.0 / kernel 6.18.58.1-1.

API `/api/version` returned 0.40.18 locally and from the existing web
Worker through `host.docker.internal`. Windows listener is 127.0.0.1 only.
Worker TCP connection to host LAN address port 11434 returned ECONNREFUSED
(111). This verifies the current local topology, not a second machine.
No Test Runner configuration was changed.

Official references: [Windows](https://docs.ollama.com/windows),
[model storage and GPU inspection](https://docs.ollama.com/faq),
[native chat metrics and schema](https://docs.ollama.com/api/chat).
