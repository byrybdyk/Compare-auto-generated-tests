# Compose Ollama (#20)

Requires Docker Desktop Linux containers, WSL2 NVIDIA GPU-PV and a compatible
Windows NVIDIA driver. This workstation: RTX2060 6144MiB, driver610.88.
[Docker GPU support](https://docs.docker.com/desktop/features/gpu/) ·
[official Ollama image](https://docs.ollama.com/docker).

Image: `ollama/ollama:0.40.18@sha256:4e0d5daa6c5cd91e27011977031466844c5ea4ba2393b35e78068835edec040b`
(Linux/amd64 manifest; index
`sha256:1cabd20e1762a7a8444bf4a7110b346d923cd77ab6c97c984434140638c913ec`).
Model: qwen2.5-coder:3b Q4_K_M,
`f72c60cabf6237b07f6e632b2c48d533cef25eda2efbd34bed21c5e9c01e6225`.
The historical container baseline used seed42/temp0/ctx4096/predict1024.
Current generation-2 runs use ctx4096/predict1024, a materialized per-run
LLM seed, and temperature 0 for the technical profile or 0.2 for pilot and
experiment profiles. The Worker records the parameters. There is no automatic
model or CPU fallback. [Protocol](../../docs/adr/0007-versioned-generation-contract.md)

## Launch from repository root

```powershell
./checks/ollama-container/start.ps1
```

Creates the configured storage directories, starts the official service,
provisions 3b only if absent, starts the base services first and verifies the full pinned
digest. Defaults are `.local/ollama/models` and `.local/ollama/cuda-cache`.
Set `BENCHMARK_OLLAMA_MODELS_DIR` and `BENCHMARK_OLLAMA_CUDA_CACHE_DIR` in a
local `.env` or PowerShell to reuse an existing installation, including the
first PC's historical E: directories. A changed upstream tag is a failed
admission, not permission to substitute a digest. On an already provisioned
installation `docker compose up -d --build` is sufficient.

For Mock-only development run `docker compose up -d --build --wait web runner`.
This starts the application and Runner without starting Ollama. The Ollama
launcher above preserves a running Web container and its optional Codex
trust configuration. Use the [Codex launcher](../codex/README.md) to enable
the WSL Gateway independently. A provider unavailable at submission returns
HTTP 503 with its readiness reason. Mock remains available and the selected
provider or model is never substituted.

To check the provider startup combinations without model generation:

```powershell
node checks/ollama-container/provider-topology-test.mjs
./checks/ollama-container/check-provider-independence.ps1 -Browser
```

The integration check uses its own Compose project and SQLite volume.
It exercises Mock without either external provider, Ollama with the existing
pinned model mounted read-only, and Codex through a test HTTPS endpoint that
only answers readiness. It checks simultaneous readiness, a stopped Gateway,
an authorization error, a TLS hostname mismatch and an empty model directory.
Each failed readiness check must reject a new run for that provider with the
same reason and create no session. The optional browser pass uses a
temporary loopback port and controlled readiness and sign-in responses.
The test uses the local pinned Ollama image and GPU. When Docker's automatic
address pools are exhausted, supply two free CIDR ranges using
`-DefaultSubnet` and `-GenerationSubnet`.

The UI is at
http://127.0.0.1:8000; Worker uses service DNS. Ollama has no published API port.
Never add `ports: 11434:11434` or privileged/host-network mode.

## First CUDA initialization

Empty driver/JIT cache is expensive on Turing: the retained first request hit
120s. Explicit one-time synthetic infrastructure preparation:

```powershell
./checks/ollama-container/start.ps1 -InitializeCudaCache
```

The setup has a separate absolute240s limit; initial observed setup129.277s.
It creates no experiment, uses no BugsInPy feedback, changes no T, subtracts
nothing from G and retries no scientific run. E: cache survives recreation.
New hardware/driver/image or empty cache may require preparation again. Every
experimental cold load/wait/generation still counts in G. If setup fails, inspect
logs/cleanup proof; do not increase experimental T or select a fallback.

## Diagnose and control

```powershell
docker compose ps
docker compose logs --tail 80 ollama
docker compose exec ollama nvidia-smi
docker compose exec ollama ollama list
docker compose exec ollama ollama ps
docker compose stop -t 30 ollama
docker compose start ollama
docker compose up -d --force-recreate ollama
```

Healthcheck uses local ollama show; UI readiness also checks version/full digest.
CLI ps and retained runtime show actual placement/context. /ollama-state is a
read-only evidence mount for Worker; no Windows observer is needed. Invalid or
missing evidence keeps cleanup unconfirmed. A client disconnect alone is not
termination proof; a GPU hang may require explicit service restart.

If restart destroys an abort log, cleanup may instead verify a different service
instance started after the original client stopped, with fresh process absence.
This does not reload the model or restart the cancelled experiment.

Do not run native and Docker inference together. Prior Windows binaries remain,
but owned native serve/observer processes were stopped after acceptance. Models
and historical results were not deleted. Model weights and CUDA cache stay on E:;
Docker image layers occupy Docker Desktop's configured image disk.

Second-computer acceptance remains [unverified](../../docs/second-machine-acceptance.md).
No physical host reboot or Codex fresh login is claimed.

## Tests and evidence

[Report](report.md), [comparison](comparison.md), raw initial/cached JSONL,
resource samples, lifecycle/cancellation/UI JSON and ZIP and regression logs
are retained here. Original Windows files remain in ../ollama/.

```powershell
node checks/ollama-container/compose-test.mjs
./checks/acceptance/local.ps1
node ui/ollama-container-test.mjs
./checks/ollama-container/lifecycle.ps1
```

Benchmark imports unchanged ../ollama/pilot.py; use a fresh output directory
and PILOT_OLLAMA_URL=http://ollama:11434. Cancellation.py exercises three cold
cancellations and a short deadline through production Provider. Tests create
controlled sessions; never execute generated benchmark code outside Runner.
