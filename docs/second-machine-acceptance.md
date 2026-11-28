# Second-computer acceptance — not yet performed

This is the remaining #16 gate. Local Windows/Docker acceptance is not evidence
of portability. Do not close #16 or declare a release from this checklist alone.
Fresh Codex UI login (#9) is a separate unverified criterion; it does not block
the Ollama path. No main merge or public release is authorized.

## Prepare a clean installation

Use a second physical developer computer and record its identifier, date,
Windows build, CPU/RAM, disks/free space, NVIDIA model/VRAM/driver (if present),
Docker Desktop/Engine/Compose and WSL versions. Record any CPU/offload deviation.
Transfer a source snapshot of `integration/v0.1` and record its commit/hash;
never transfer `.local`, Docker volumes, Codex credentials, gateway tokens,
certificates/private keys, or a copy of the first computer's run database.
Build the images locally. Source transfer itself does not prove reproducibility.

Follow [the pinned official Compose setup](../checks/ollama-container/README.md):
Ollama0.40.18 Linux/amd64 image digest
`4e0d5daa6c5cd91e27011977031466844c5ea4ba2393b35e78068835edec040b`.
No Windows Ollama installation is required. Use E:/Ollama/models and
E:/Ollama/cuda-cache on an adequately sized disk. If the second
computer has no E: drive, record and review a local path adjustment rather than
silently writing weights to C:. Never expose the API to the LAN.

Pull `qwen2.5-coder:3b`, verify digest
`f72c60cabf6237b07f6e632b2c48d533cef25eda2efbd34bed21c5e9c01e6225`,
Q4_K_M, and the pinned context/options. A changed digest is a failed admission,
not permission to substitute another model. First synthetic CUDA preparation
is infrastructure setup, recorded separately; experimental T remains120.
From repository root:

```powershell
./checks/ollama-container/start.ps1 -InitializeCudaCache
./pilots/youtube-dl-1/check.ps1
./checks/acceptance/local.ps1
node ui/acceptance-ollama.mjs
```

Node/browser checks require `npm ci --prefix ui` and Edge (or a supported
Playwright browser selected with `BENCHMARK_BROWSER`). Check the UI on loopback
port8000, no host listener on11434, Worker internal connectivity, exact model/runtime
and no LAN exposure. Verify E: storage and that C: has no model weight files.
The local suite's real gateway-credential absence check is conditional on a
configured Codex connection; record when Codex is not configured.

Save all command exit codes, versions, raw UI/API results and ZIPs. Record the
default run and three independent A/C x Full/Short repeats without selecting
based on D/F. Runtime incompatibility and generation failures remain actual
outcomes. Test cold/warm cancellation, crash recovery, fresh data persistence
and absence of owned evaluation containers after completion.

## Codex portability — separate status

If testing Codex on the second computer, provision its protected WSL2 service
using [the Codex instructions](../checks/codex/README.md). Perform a fresh
official login and real gpt-6.2-sol A/C through UI. Never copy credentials from
the first computer. Save sanitized evidence only. If these steps are not
performed, record Codex portability as UNVERIFIED; local #2 admission is not a
substitute. A simulated sign-in browser test does not complete #9.

## Evidence to attach to #16

- Second-computer inventory and source commit/archive SHA-256.
- Official Ollama version, model digest/quantization/options and actual offload.
- Official image digest, CUDA-cache state and separate initialization duration.
- Compose/pair/suite results; default/repeated UI sessions and exported ZIPs.
- Cold/warm stop evidence, restart behavior, persistent data and isolation.
- Explicit separate Codex status and any deviations or failures.

Only actual observations may tick the second-computer criterion. Release and
main integration remain separate actions after all required evidence exists.
